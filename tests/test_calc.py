from decimal import Decimal as D

import pytest

from app.errors import AppError
from app.services import calc
from app.services.calc import PositionState


def test_buy_average_price():
    state = calc.apply_buy(PositionState(), D(10), D(100), "USD", None)
    assert (state.shares, state.avg_cost_usd) == (D(10), D(100))
    state = calc.apply_buy(state, D(10), D(120), "USD", None)
    assert (state.shares, state.avg_cost_usd) == (D(20), D(110))


def test_buy_in_foreign_currency_is_converted():
    state = calc.apply_buy(PositionState(), D(10), D(90), "EUR", D("0.9"))
    assert state.avg_cost_usd == D(100)


def test_buy_foreign_currency_requires_rate():
    with pytest.raises(AppError) as exc:
        calc.apply_buy(PositionState(), D(1), D(10), "EUR", None)
    assert exc.value.status == 400


def test_partial_sell_keeps_avg_and_counts_pnl():
    state = PositionState(shares=D(10), avg_cost_usd=D(100))
    state, pnl = calc.apply_sell(state, D(4), D(600), "USD", None)
    assert pnl == D(200)
    assert (state.shares, state.avg_cost_usd, state.realized_pnl_usd) == (D(6), D(100), D(200))


def test_full_sell_resets_avg():
    state = PositionState(shares=D(10), avg_cost_usd=D(100))
    state, pnl = calc.apply_sell(state, D(10), D(900), "USD", None)
    assert pnl == D(-100)
    assert (state.shares, state.avg_cost_usd) == (D(0), D(0))


def test_sell_more_than_owned_fails():
    with pytest.raises(AppError) as exc:
        calc.apply_sell(PositionState(shares=D(1), avg_cost_usd=D(10)), D(2), D(30), "USD", None)
    assert exc.value.status == 422


def test_split_and_reverse_split():
    state = PositionState(shares=D(10), avg_cost_usd=D(100))
    split = calc.apply_split(state, 2, 1)
    assert (split.shares, split.avg_cost_usd) == (D(20), D(50))
    reverse = calc.apply_split(state, 1, 4)
    assert (reverse.shares, reverse.avg_cost_usd) == (D("2.5"), D(400))


def test_dividends_converted_to_usd():
    state, usd = calc.apply_dividends(PositionState(shares=D(1)), D(9), "EUR", D("0.9"))
    assert usd == D(10)
    assert state.dividends_usd == D(10)
