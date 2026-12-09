"""Технические функции (documentation/logic/functions/tech).

Все функции принимают соединение `conn` и `user_id` (Telegram ID владельца
портфеля) и выполняются в рамках транзакции вызывающей бизнес-функции.
"""

import re
from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

import asyncpg

from app.errors import bad_request, conflict, not_found, unprocessable
from app.repositories import balances, instruments, operations, positions
from app.services import calc
from app.services.calc import PositionState

_CURRENCY_RE = re.compile(r"^[A-Z]{3}$")


def normalize_currency(currency: str | None) -> str:
    if not currency or not str(currency).strip():
        raise bad_request("Не указана валюта")
    value = str(currency).strip().upper()
    if not _CURRENCY_RE.match(value):
        raise unprocessable(f"Некорректный код валюты: {currency!r} (нужен ISO-код из 3 букв)")
    return value


# ---------------------------------------------------------------- instruments


async def add_instrument(
    conn: asyncpg.Connection,
    user_id: int,
    ticker: str | None,
    company: str | None,
    invest_idea: str | None,
    target_weight: Decimal | None,
) -> dict[str, Any]:
    if not ticker or not company or not invest_idea or target_weight is None:
        raise bad_request("Обязательные параметры: ticker, company, invest_idea, target_weight")
    ticker = ticker.strip().upper()
    if await instruments.get_by_ticker(conn, user_id, ticker) is not None:
        raise unprocessable(f"Инструмент с тикером {ticker} уже существует")
    if not (Decimal(0) < target_weight < Decimal(100)):
        raise unprocessable("target_weight должен быть больше 0 и меньше 100")
    return await instruments.insert(
        conn, user_id, ticker, company.strip(), invest_idea, target_weight
    )


async def update_instrument(
    conn: asyncpg.Connection,
    user_id: int,
    instrument_id: UUID | None,
    invest_idea: str | None = None,
    target_weight: Decimal | None = None,
) -> dict[str, Any]:
    if instrument_id is None:
        raise bad_request("Не указан id инструмента")
    if await instruments.get_by_id(conn, user_id, instrument_id) is None:
        raise not_found(f"Инструмент {instrument_id} не найден")
    if target_weight is not None and not (Decimal(0) <= target_weight <= Decimal(100)):
        raise unprocessable("target_weight должен быть в диапазоне от 0 до 100")
    return await instruments.update(conn, user_id, instrument_id, invest_idea, target_weight)


# ----------------------------------------------------------------- operations


async def add_operation_type(conn: asyncpg.Connection, operation: str | None) -> dict[str, Any]:
    """Справочник типов операций общий для всех пользователей."""
    if not operation or not operation.strip():
        raise bad_request("Не указан код операции")
    row = await conn.fetchrow(
        "INSERT INTO operation_type (id, operation) "
        "VALUES ((SELECT COALESCE(MAX(id), 0) + 1 FROM operation_type), $1) "
        "RETURNING id, operation",
        operation.strip().upper(),
    )
    return dict(row)


async def add_operation(
    conn: asyncpg.Connection,
    user_id: int,
    *,
    operation_type_id: int | None,
    instrument_id: UUID | None = None,
    executed_at: datetime | None = None,
    shares: Decimal | None = None,
    price_per_share: Decimal | None = None,
    cash_amount: Decimal | None = None,
    currency: str | None = None,
    exchange_rate: Decimal | None = None,
    split_numerator: int | None = None,
    split_denominator: int | None = None,
) -> dict[str, Any]:
    if operation_type_id is None:
        raise bad_request("Не указан operation_type_id")
    if not await operations.operation_type_exists(conn, operation_type_id):
        raise bad_request(f"Неизвестный operation_type_id: {operation_type_id}")
    if currency == "USD":
        exchange_rate = None  # для USD курс не хранится (ограничение БД)
    return await operations.insert(
        conn,
        user_id,
        instrument_id=instrument_id,
        operation_type_id=operation_type_id,
        executed_at=executed_at,
        shares=shares,
        price_per_share=price_per_share,
        cash_amount=cash_amount,
        currency=currency,
        exchange_rate=exchange_rate,
        split_numerator=split_numerator,
        split_denominator=split_denominator,
    )


async def get_operations(
    conn: asyncpg.Connection,
    user_id: int,
    *,
    instrument_id: UUID | None = None,
    operation_type_id: int | None = None,
    created_after: datetime | None = None,
    created_before: datetime | None = None,
    executed_after: datetime | None = None,
    executed_before: datetime | None = None,
    shares: Decimal | None = None,
    price_per_share: Decimal | None = None,
    cash_over: Decimal | None = None,
    cash_below: Decimal | None = None,
    currency: str | None = None,
    include_canceled: bool = False,
) -> list[dict[str, Any]]:
    return await operations.search(
        conn,
        user_id,
        instrument_id=instrument_id,
        operation_type_id=operation_type_id,
        created_after=created_after,
        created_before=created_before,
        executed_after=executed_after,
        executed_before=executed_before,
        shares=shares,
        price_per_share=price_per_share,
        cash_over=cash_over,
        cash_below=cash_below,
        currency=normalize_currency(currency) if currency else None,
        include_canceled=include_canceled,
    )


async def cancel_operation(
    conn: asyncpg.Connection, user_id: int, operation_id: UUID | None
) -> dict[str, Any]:
    if operation_id is None:
        raise bad_request("Не указан operation_id")
    row = await operations.mark_canceled(conn, user_id, operation_id)
    if row is None:
        raise not_found(f"Операция {operation_id} не найдена")
    return row


# ------------------------------------------------------------------- balances


async def apply_cash_change(
    conn: asyncpg.Connection, user_id: int, currency: str, amount: Decimal
) -> None:
    await balances.add_amount(conn, user_id, currency, amount)


async def recalc_balances(conn: asyncpg.Connection, user_id: int) -> list[dict[str, Any]]:
    """Очищает балансы пользователя и пересчитывает остатки по всем его операциям."""
    await balances.clear(conn, user_id)
    for row in await operations.cash_totals(conn, user_id):
        await balances.add_amount(conn, user_id, row["currency"], row["cash_balance"])
    return await balances.list_all(conn, user_id)


# ------------------------------------------------------------------ positions


async def cleanup_portfolio(
    conn: asyncpg.Connection, user_id: int, instrument_id: UUID | None
) -> None:
    if instrument_id is None:
        raise bad_request("Не указан instrument_id")
    await positions.delete(conn, user_id, instrument_id)


async def update_portfolio_position(
    conn: asyncpg.Connection,
    user_id: int,
    instrument_id: UUID,
    shares: Decimal | None = None,
    avg_cost_usd: Decimal | None = None,
    realized_pnl_usd: Decimal | None = None,
    dividends_usd: Decimal | None = None,
) -> dict[str, Any]:
    """shares / avg_cost_usd устанавливаются, realized_pnl_usd / dividends_usd прибавляются.

    Позиция создаётся только при покупке (переданы shares и avg_cost_usd без
    realized_pnl_usd / dividends_usd). Для SELL, DIVIDENDS и SPLIT без позиции — 409.
    """
    current = await positions.get(conn, user_id, instrument_id, for_update=True)
    if current is None:
        is_buy = (
            shares is not None
            and avg_cost_usd is not None
            and realized_pnl_usd is None
            and dividends_usd is None
        )
        if not is_buy:
            raise conflict("Позиция по инструменту ещё не создана")
        state = PositionState(shares=shares, avg_cost_usd=avg_cost_usd)
    else:
        old = PositionState.from_row(current)
        state = PositionState(
            shares=shares if shares is not None else old.shares,
            avg_cost_usd=avg_cost_usd if avg_cost_usd is not None else old.avg_cost_usd,
            realized_pnl_usd=old.realized_pnl_usd + (realized_pnl_usd or calc.ZERO),
            dividends_usd=old.dividends_usd + (dividends_usd or calc.ZERO),
        )
    await positions.upsert(
        conn,
        user_id,
        instrument_id,
        state.shares,
        state.avg_cost_usd,
        state.realized_pnl_usd,
        state.dividends_usd,
    )
    row = await positions.get(conn, user_id, instrument_id)
    assert row is not None
    return row


async def recalc_portfolio_positions(
    conn: asyncpg.Connection, user_id: int, instrument_id: UUID | None
) -> dict[str, Any] | None:
    """Полный пересчёт позиции по журналу операций (без отменённых).

    Использует расчётные формулы buy/sell/split/dividends из services.calc, но
    не вызывает сами бизнес-функции: они создают операции и меняют балансы.
    """
    if instrument_id is None:
        raise bad_request("Не указан instrument_id")
    if await instruments.get_by_id(conn, user_id, instrument_id) is None:
        raise not_found(f"Инструмент {instrument_id} не найден")

    await cleanup_portfolio(conn, user_id, instrument_id)
    ops = await get_operations(
        conn, user_id, instrument_id=instrument_id, include_canceled=False
    )

    state: PositionState | None = None
    for op in ops:
        op_type = op["operation_type_id"]
        if op_type == calc.OP_BUY:
            state = calc.apply_buy(
                state or PositionState(),
                op["shares"],
                op["price_per_share"],
                op["currency"],
                op["exchange_rate"],
            )
            continue

        if state is None:
            raise unprocessable(
                f"Операция {op['operation_type']} от {op['executed_at']:%Y-%m-%d %H:%M} "
                "идёт раньше первой покупки: позиция не может быть рассчитана"
            )
        if op_type == calc.OP_SELL:
            state, _ = calc.apply_sell(
                state, op["shares"], op["cash_amount"], op["currency"], op["exchange_rate"]
            )
        elif op_type == calc.OP_DIVIDENDS:
            state, _ = calc.apply_dividends(
                state, op["cash_amount"], op["currency"], op["exchange_rate"]
            )
        elif op_type == calc.OP_SPLIT:
            state = calc.apply_split(state, op["split_numerator"], op["split_denominator"])

    if state is None:
        return None
    await positions.upsert(
        conn,
        user_id,
        instrument_id,
        state.shares,
        state.avg_cost_usd,
        state.realized_pnl_usd,
        state.dividends_usd,
    )
    return await positions.get(conn, user_id, instrument_id)
