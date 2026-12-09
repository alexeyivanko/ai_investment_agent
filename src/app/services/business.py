"""Бизнес-функции (documentation/logic/functions/business).

Каждая функция работает в рамках портфеля одного пользователя (`user_id` — Telegram ID).
Каждая операция записи выполняется в одной транзакции БД: при любой ошибке все
изменения откатываются. Ошибки возвращаются как AppError с кодами из документации.
"""

from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from app.db import Database
from app.errors import bad_request, conflict, not_found, unprocessable
from app.repositories import balances, instruments, positions
from app.services import calc, tech
from app.services.calc import PositionState


# ------------------------------------------------------------------ helpers


def _require_positive(name: str, value: Decimal | None) -> None:
    if value is not None and value <= 0:
        raise unprocessable(f"{name} должен быть больше 0")


def _prepare_rate(currency: str, exchange_rate: Decimal | None) -> Decimal | None:
    """Для не-USD валюты курс обязателен; для USD курс не хранится."""
    if currency == "USD":
        return None
    if exchange_rate is None:
        raise bad_request(f"Для валюты {currency} необходим exchange_rate")
    _require_positive("exchange_rate", exchange_rate)
    return calc.q10(exchange_rate)


def _prepare_trade(
    shares: Decimal | None,
    price_per_share: Decimal | None,
    full_price: Decimal | None,
    currency: str | None,
    exchange_rate: Decimal | None,
) -> tuple[Decimal, Decimal, Decimal, str, Decimal | None]:
    """Общая валидация и расчёт недостающего параметра для BUY / SELL."""
    currency_code = tech.normalize_currency(currency)
    _require_positive("shares", shares)
    _require_positive("full_price", full_price)
    _require_positive("price_per_share", price_per_share)
    rate = _prepare_rate(currency_code, exchange_rate)

    provided = [v for v in (shares, price_per_share, full_price) if v is not None]
    if len(provided) < 2:
        raise bad_request("Нужно передать минимум два параметра из: shares, price_per_share, full_price")

    if shares is not None:
        shares = calc.q8(shares)
    if price_per_share is not None:
        price_per_share = calc.q8(price_per_share)
    if full_price is not None:
        full_price = calc.q8(full_price)

    if shares is None:
        shares = calc.q8(full_price / price_per_share)  # type: ignore[operator]
    elif full_price is None:
        full_price = calc.q8(shares * price_per_share)  # type: ignore[operator]
    elif price_per_share is None:
        price_per_share = calc.q8(full_price / shares)

    if shares <= 0 or price_per_share <= 0 or full_price <= 0:  # type: ignore[operator]
        raise unprocessable("Рассчитанные значения shares, price_per_share и full_price должны быть больше 0")
    return shares, price_per_share, full_price, currency_code, rate  # type: ignore[return-value]


async def _require_instrument(conn, user_id: int, instrument_id: UUID | None) -> dict[str, Any]:
    if instrument_id is None:
        raise bad_request("Не указан instrument_id")
    instrument = await instruments.get_by_id(conn, user_id, instrument_id)
    if instrument is None:
        raise not_found(f"Инструмент {instrument_id} не найден")
    return instrument


# ------------------------------------------------------------------- reads


async def get_instruments(db: Database, user_id: int) -> list[dict[str, Any]]:
    async with db.connection() as conn:
        return await instruments.list_all(conn, user_id)


async def get_portfolio_positions(
    db: Database, user_id: int, instrument_id: UUID | None = None
) -> list[dict[str, Any]]:
    async with db.connection() as conn:
        if instrument_id is None:
            return await positions.list_all(conn, user_id)
        row = await positions.get(conn, user_id, instrument_id)
        return [row] if row else []


async def get_balance_data(
    db: Database, user_id: int, currency: str | None = None
) -> list[dict[str, Any]]:
    async with db.connection() as conn:
        if not currency:
            return await balances.list_all(conn, user_id)
        code = tech.normalize_currency(currency)
        row = await balances.get(conn, user_id, code)
        if row is None:
            raise not_found(f"Баланс в валюте {code} не найден")
        return [row]


async def get_operations(db: Database, user_id: int, **filters: Any) -> list[dict[str, Any]]:
    async with db.connection() as conn:
        return await tech.get_operations(conn, user_id, **filters)


# ------------------------------------------------------------------ trading


async def buy_position(
    db: Database,
    user_id: int,
    *,
    instrument_id: UUID | None,
    currency: str | None,
    shares: Decimal | None = None,
    price_per_share: Decimal | None = None,
    full_price: Decimal | None = None,
    executed_at: datetime | None = None,
    exchange_rate: Decimal | None = None,
) -> dict[str, Any]:
    shares, price_per_share, full_price, currency, rate = _prepare_trade(
        shares, price_per_share, full_price, currency, exchange_rate
    )
    async with db.transaction() as conn:
        await _require_instrument(conn, user_id, instrument_id)
        current = await positions.get(conn, user_id, instrument_id, for_update=True)  # type: ignore[arg-type]
        new_state = calc.apply_buy(
            PositionState.from_row(current), shares, price_per_share, currency, rate
        )
        operation = await tech.add_operation(
            conn,
            user_id,
            instrument_id=instrument_id,
            operation_type_id=calc.OP_BUY,
            executed_at=executed_at,
            shares=shares,
            price_per_share=price_per_share,
            cash_amount=full_price,
            currency=currency,
            exchange_rate=rate,
        )
        await tech.apply_cash_change(conn, user_id, currency, -full_price)
        position = await tech.update_portfolio_position(
            conn,
            user_id,
            instrument_id,  # type: ignore[arg-type]
            shares=new_state.shares,
            avg_cost_usd=new_state.avg_cost_usd,
        )
        balance = await balances.get(conn, user_id, currency)
    return {"operation": operation, "position": position, "balance": balance}


async def sell_position(
    db: Database,
    user_id: int,
    *,
    instrument_id: UUID | None,
    currency: str | None,
    shares: Decimal | None = None,
    price_per_share: Decimal | None = None,
    full_price: Decimal | None = None,
    executed_at: datetime | None = None,
    exchange_rate: Decimal | None = None,
) -> dict[str, Any]:
    shares, price_per_share, full_price, currency, rate = _prepare_trade(
        shares, price_per_share, full_price, currency, exchange_rate
    )
    async with db.transaction() as conn:
        await _require_instrument(conn, user_id, instrument_id)
        current = await positions.get(conn, user_id, instrument_id, for_update=True)  # type: ignore[arg-type]
        new_state, pnl_usd = calc.apply_sell(
            PositionState.from_row(current), shares, full_price, currency, rate
        )
        operation = await tech.add_operation(
            conn,
            user_id,
            instrument_id=instrument_id,
            operation_type_id=calc.OP_SELL,
            executed_at=executed_at,
            shares=shares,
            price_per_share=price_per_share,
            cash_amount=full_price,
            currency=currency,
            exchange_rate=rate,
        )
        await tech.apply_cash_change(conn, user_id, currency, full_price)
        position = await tech.update_portfolio_position(
            conn,
            user_id,
            instrument_id,  # type: ignore[arg-type]
            shares=new_state.shares,
            realized_pnl_usd=pnl_usd,
            # при полной продаже средняя цена обнуляется
            avg_cost_usd=calc.ZERO if new_state.shares == 0 else None,
        )
        balance = await balances.get(conn, user_id, currency)
    return {
        "operation": operation,
        "position": position,
        "balance": balance,
        "realized_pnl_usd_for_this_sale": pnl_usd,
    }


async def split_position(
    db: Database,
    user_id: int,
    *,
    instrument_id: UUID | None,
    split_numerator: int | None,
    split_denominator: int | None,
    executed_at: datetime | None = None,
) -> dict[str, Any]:
    if instrument_id is None or split_numerator is None or split_denominator is None:
        raise bad_request("Обязательные параметры: instrument_id, split_numerator, split_denominator")
    if split_numerator <= 0 or split_denominator <= 0:
        raise bad_request("split_numerator и split_denominator должны быть больше 0")
    async with db.transaction() as conn:
        await _require_instrument(conn, user_id, instrument_id)
        current = await positions.get(conn, user_id, instrument_id, for_update=True)
        if current is None:
            raise not_found("Позиция по инструменту не найдена")
        new_state = calc.apply_split(
            PositionState.from_row(current), split_numerator, split_denominator
        )
        operation = await tech.add_operation(
            conn,
            user_id,
            instrument_id=instrument_id,
            operation_type_id=calc.OP_SPLIT,
            executed_at=executed_at,
            split_numerator=split_numerator,
            split_denominator=split_denominator,
        )
        position = await tech.update_portfolio_position(
            conn,
            user_id,
            instrument_id,
            shares=new_state.shares,
            avg_cost_usd=new_state.avg_cost_usd,
        )
    return {"operation": operation, "position": position}


async def add_dividends(
    db: Database,
    user_id: int,
    *,
    instrument_id: UUID | None,
    dividends_amount: Decimal | None,
    currency: str | None,
    executed_at: datetime | None = None,
    exchange_rate: Decimal | None = None,
) -> dict[str, Any]:
    if instrument_id is None or dividends_amount is None:
        raise bad_request("Обязательные параметры: instrument_id, dividends_amount, currency")
    code = tech.normalize_currency(currency)
    _require_positive("dividends_amount", dividends_amount)
    rate = _prepare_rate(code, exchange_rate)
    amount = calc.q8(dividends_amount)
    async with db.transaction() as conn:
        await _require_instrument(conn, user_id, instrument_id)
        current = await positions.get(conn, user_id, instrument_id, for_update=True)
        if current is None:
            raise conflict("По инструменту нет позиции в портфеле (ни текущей, ни закрытой)")
        _, amount_usd = calc.apply_dividends(PositionState.from_row(current), amount, code, rate)
        operation = await tech.add_operation(
            conn,
            user_id,
            instrument_id=instrument_id,
            operation_type_id=calc.OP_DIVIDENDS,
            executed_at=executed_at,
            cash_amount=amount,
            currency=code,
            exchange_rate=rate,
        )
        await tech.apply_cash_change(conn, user_id, code, amount)
        position = await tech.update_portfolio_position(
            conn, user_id, instrument_id, dividends_usd=amount_usd
        )
        balance = await balances.get(conn, user_id, code)
    return {
        "operation": operation,
        "position": position,
        "balance": balance,
        "dividends_amount_usd": amount_usd,
    }


# --------------------------------------------------------------- cash flows


async def deposit(
    db: Database,
    user_id: int,
    *,
    currency: str | None,
    amount: Decimal | None,
    executed_at: datetime | None = None,
    exchange_rate: Decimal | None = None,
) -> dict[str, Any]:
    if amount is None:
        raise bad_request("Обязательные параметры: currency, amount")
    code = tech.normalize_currency(currency)
    _require_positive("amount", amount)
    rate = _prepare_rate(code, exchange_rate)
    amount = calc.q8(amount)
    async with db.transaction() as conn:
        await tech.apply_cash_change(conn, user_id, code, amount)
        operation = await tech.add_operation(
            conn,
            user_id,
            operation_type_id=calc.OP_DEPOSIT,
            executed_at=executed_at,
            cash_amount=amount,
            currency=code,
            exchange_rate=rate,
        )
        balance = await balances.get(conn, user_id, code)
    return {"operation": operation, "balance": balance}


async def withdrawal(
    db: Database,
    user_id: int,
    *,
    currency: str | None,
    amount: Decimal | None,
    executed_at: datetime | None = None,
    exchange_rate: Decimal | None = None,
) -> dict[str, Any]:
    if amount is None:
        raise bad_request("Обязательные параметры: currency, amount")
    code = tech.normalize_currency(currency)
    _require_positive("amount", amount)
    rate = _prepare_rate(code, exchange_rate)
    amount = calc.q8(amount)
    async with db.transaction() as conn:
        if await balances.get(conn, user_id, code) is None:
            raise not_found(f"На балансе нет средств в валюте {code}")
        await tech.apply_cash_change(conn, user_id, code, -amount)
        operation = await tech.add_operation(
            conn,
            user_id,
            operation_type_id=calc.OP_WITHDRAWAL,
            executed_at=executed_at,
            cash_amount=amount,
            currency=code,
            exchange_rate=rate,
        )
        balance = await balances.get(conn, user_id, code)
    return {"operation": operation, "balance": balance}


# ------------------------------------------------------------------- cancel


async def cancel_action(
    db: Database, user_id: int, *, operation_id: UUID | None
) -> dict[str, Any]:
    if operation_id is None:
        raise bad_request("Не указан operation_id")
    async with db.transaction() as conn:
        operation = await tech.cancel_operation(conn, user_id, operation_id)
        new_balances = await tech.recalc_balances(conn, user_id)
        position = None
        if operation["instrument_id"] is not None:
            position = await tech.recalc_portfolio_positions(
                conn, user_id, operation["instrument_id"]
            )
    return {"canceled_operation": operation, "balances": new_balances, "position": position}


async def recalc_portfolio_positions(
    db: Database, user_id: int, *, instrument_id: UUID | None
) -> dict[str, Any]:
    """Пересчёт позиции по журналу (например, после добавления операции задним числом)."""
    async with db.transaction() as conn:
        position = await tech.recalc_portfolio_positions(conn, user_id, instrument_id)
    return {"position": position}


# ------------------------------------------------------------- invest ideas


async def add_invest_idea(
    db: Database,
    user_id: int,
    *,
    ticker: str | None,
    company: str | None,
    invest_idea: str | None,
    target_weight: Decimal | None,
) -> dict[str, Any]:
    if not ticker or not company or not invest_idea or target_weight is None:
        raise bad_request("Обязательные параметры: ticker, company, invest_idea, target_weight")
    if not (Decimal(1) <= target_weight <= Decimal(100)):
        raise unprocessable("target_weight должен быть в диапазоне от 1 до 100")
    async with db.transaction() as conn:
        return await tech.add_instrument(conn, user_id, ticker, company, invest_idea, target_weight)


async def update_invest_idea(
    db: Database,
    user_id: int,
    *,
    instrument_id: UUID | None,
    invest_idea: str | None,
    target_weight: Decimal | None,
) -> dict[str, Any]:
    if instrument_id is None or not invest_idea or target_weight is None:
        raise bad_request("Обязательные параметры: instrument_id, invest_idea, target_weight")
    if not (Decimal(1) <= target_weight <= Decimal(100)):
        raise unprocessable("target_weight должен быть в диапазоне от 1 до 100")
    async with db.transaction() as conn:
        return await tech.update_instrument(conn, user_id, instrument_id, invest_idea, target_weight)


async def archive_invest_idea(
    db: Database, user_id: int, *, instrument_id: UUID | None, invest_idea: str | None
) -> dict[str, Any]:
    if instrument_id is None or not invest_idea:
        raise bad_request("Обязательные параметры: instrument_id, invest_idea")
    async with db.transaction() as conn:
        # target_weight = 0 допустим только для архивации, поэтому идём напрямую в update_instrument
        return await tech.update_instrument(
            conn, user_id, instrument_id, invest_idea, target_weight=Decimal(0)
        )


async def add_instrument(
    db: Database,
    user_id: int,
    *,
    ticker: str | None,
    company: str | None,
    invest_idea: str | None,
    target_weight: Decimal | None,
) -> dict[str, Any]:
    """Добавление инструмента (use case BUY: акции нет в списке инструментов)."""
    async with db.transaction() as conn:
        return await tech.add_instrument(conn, user_id, ticker, company, invest_idea, target_weight)
