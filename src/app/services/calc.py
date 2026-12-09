"""Чистая расчётная логика позиций.

Используется и бизнес-функциями (buy/sell/split/dividends), и пересчётом
recalc_portfolio_positions. Здесь нет обращений к БД, поэтому пересчёт не
создаёт новых операций и не меняет денежные балансы.

Все значения округляются до 8 знаков (как NUMERIC(20,8) в БД), чтобы живой
расчёт и пересчёт с нуля давали одинаковый результат.
"""

from dataclasses import dataclass, replace
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from app.errors import bad_request, unprocessable

OP_BUY = 1
OP_SELL = 2
OP_DIVIDENDS = 3
OP_SPLIT = 4
OP_DEPOSIT = 5
OP_WITHDRAWAL = 6

ZERO = Decimal(0)
_Q8 = Decimal("1e-8")
_Q10 = Decimal("1e-10")


def q8(value: Decimal) -> Decimal:
    return value.quantize(_Q8, rounding=ROUND_HALF_UP)


def q10(value: Decimal) -> Decimal:
    return value.quantize(_Q10, rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class PositionState:
    shares: Decimal = ZERO
    avg_cost_usd: Decimal = ZERO
    realized_pnl_usd: Decimal = ZERO
    dividends_usd: Decimal = ZERO

    @classmethod
    def from_row(cls, row: dict[str, Any] | None) -> "PositionState":
        if row is None:
            return cls()
        return cls(
            shares=row["shares"],
            avg_cost_usd=row["avg_cost_usd"],
            realized_pnl_usd=row["realized_pnl_usd"],
            dividends_usd=row["dividends_usd"],
        )


def to_usd(amount: Decimal, currency: str, exchange_rate: Decimal | None) -> Decimal:
    """Перевод в USD: amount / exchange_rate (курс = единиц валюты за 1 USD)."""
    if currency == "USD":
        return amount
    if exchange_rate is None or exchange_rate <= 0:
        raise bad_request("Для валюты, отличной от USD, нужен exchange_rate > 0")
    return q8(amount / exchange_rate)


def apply_buy(
    state: PositionState,
    shares: Decimal,
    price_per_share: Decimal,
    currency: str,
    exchange_rate: Decimal | None,
) -> PositionState:
    price_usd = to_usd(price_per_share, currency, exchange_rate)
    new_shares = state.shares + shares
    new_avg = q8((state.shares * state.avg_cost_usd + shares * price_usd) / new_shares)
    return replace(state, shares=new_shares, avg_cost_usd=new_avg)


def apply_sell(
    state: PositionState,
    shares: Decimal,
    full_price: Decimal,
    currency: str,
    exchange_rate: Decimal | None,
) -> tuple[PositionState, Decimal]:
    """Возвращает новое состояние и реализованный PnL этой продажи (USD)."""
    if shares > state.shares:
        raise unprocessable(
            f"Нельзя продать {shares} акций: в портфеле только {state.shares}"
        )
    full_price_usd = to_usd(full_price, currency, exchange_rate)
    pnl = q8(full_price_usd - state.avg_cost_usd * shares)
    new_shares = state.shares - shares
    new_avg = ZERO if new_shares == 0 else state.avg_cost_usd
    new_state = replace(
        state,
        shares=new_shares,
        avg_cost_usd=new_avg,
        realized_pnl_usd=state.realized_pnl_usd + pnl,
    )
    return new_state, pnl


def apply_split(state: PositionState, numerator: int, denominator: int) -> PositionState:
    new_shares = q8(state.shares * numerator / denominator)
    new_avg = q8(state.avg_cost_usd * denominator / numerator)
    if new_shares == 0:
        new_avg = ZERO
    return replace(state, shares=new_shares, avg_cost_usd=new_avg)


def apply_dividends(
    state: PositionState,
    amount: Decimal,
    currency: str,
    exchange_rate: Decimal | None,
) -> tuple[PositionState, Decimal]:
    amount_usd = to_usd(amount, currency, exchange_rate)
    return replace(state, dividends_usd=state.dividends_usd + amount_usd), amount_usd
