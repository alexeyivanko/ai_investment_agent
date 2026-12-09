from datetime import datetime, timezone
from decimal import Decimal as D

import pytest

from app.errors import AppError
from app.repositories import balances, operations, positions
from app.services import business, tech


USER = 1001
OTHER_USER = 2002


def at(day: int) -> datetime:
    return datetime(2026, 1, day, 12, 0, tzinfo=timezone.utc)


async def make_instrument(db, ticker="AAPL", weight=10):
    return await business.add_invest_idea(
        db,
        USER,
        ticker=ticker,
        company=f"{ticker} Inc.",
        invest_idea="idea",
        target_weight=D(weight),
    )


async def position(db, instrument_id):
    rows = await business.get_portfolio_positions(db, USER, instrument_id)
    return rows[0] if rows else None


async def balance(db, currency="USD"):
    rows = await business.get_balance_data(db, USER, currency)
    return rows[0]["cash_balance"]


async def count_operations(db) -> int:
    async with db.connection() as conn:
        return len(await operations.search(conn, USER, include_canceled=True))


async def buy(db, iid, shares, price, day, currency="USD", rate=None):
    return await business.buy_position(db, USER,
        instrument_id=iid,
        shares=D(shares),
        price_per_share=D(price),
        currency=currency,
        exchange_rate=D(rate) if rate else None,
        executed_at=at(day),
    )


async def sell(db, iid, shares, price, day):
    return await business.sell_position(db, USER,
        instrument_id=iid,
        shares=D(shares),
        price_per_share=D(price),
        currency="USD",
        executed_at=at(day),
    )


# --------------------------------------------------------------------- BUY


async def test_deposit_and_buy(db):
    inst = await make_instrument(db)
    await business.deposit(db, USER, currency="usd", amount=D(10000), executed_at=at(1))
    result = await buy(db, inst["id"], 10, 100, 2)

    assert result["position"]["shares"] == D(10)
    assert result["position"]["avg_cost_usd"] == D(100)
    assert await balance(db) == D(9000)

    await buy(db, inst["id"], 10, 120, 3)
    pos = await position(db, inst["id"])
    assert (pos["shares"], pos["avg_cost_usd"]) == (D(20), D(110))
    assert await balance(db) == D(7800)


async def test_buy_calculates_missing_parameter(db):
    inst = await make_instrument(db)
    result = await business.buy_position(db, USER, instrument_id=inst["id"], shares=D(4), full_price=D(402), currency="USD"
    )
    assert result["operation"]["price_per_share"] == D("100.5")

    result = await business.buy_position(db, USER, instrument_id=inst["id"], price_per_share=D(50), full_price=D(500), currency="USD"
    )
    assert result["operation"]["shares"] == D(10)


async def test_buy_in_foreign_currency(db):
    inst = await make_instrument(db)
    await business.deposit(db, USER, currency="EUR", amount=D(1000), exchange_rate=D("0.9"))
    result = await buy(db, inst["id"], 10, 90, 2, currency="EUR", rate="0.9")
    assert result["position"]["avg_cost_usd"] == D(100)
    assert await balance(db, "EUR") == D(100)


async def test_buy_validation_errors(db):
    inst = await make_instrument(db)
    iid = inst["id"]

    with pytest.raises(AppError) as exc:  # меньше двух из трёх параметров
        await business.buy_position(db, USER, instrument_id=iid, shares=D(1), currency="USD")
    assert exc.value.status == 400

    with pytest.raises(AppError) as exc:  # нет курса для не-USD
        await business.buy_position(db, USER, instrument_id=iid, shares=D(1), price_per_share=D(1), currency="EUR"
        )
    assert exc.value.status == 400

    with pytest.raises(AppError) as exc:  # отрицательное количество
        await business.buy_position(db, USER, instrument_id=iid, shares=D(-1), price_per_share=D(1), currency="USD"
        )
    assert exc.value.status == 422

    with pytest.raises(AppError) as exc:  # неизвестный инструмент
        await business.buy_position(db, USER,
            instrument_id="00000000-0000-0000-0000-000000000000",
            shares=D(1),
            price_per_share=D(1),
            currency="USD",
        )
    assert exc.value.status == 404
    assert await count_operations(db) == 0


# -------------------------------------------------------------------- SELL


async def test_partial_and_full_sell(db):
    inst = await make_instrument(db)
    iid = inst["id"]
    await business.deposit(db, USER, currency="USD", amount=D(10000), executed_at=at(1))
    await buy(db, iid, 10, 100, 2)

    result = await sell(db, iid, 4, 150, 3)
    assert result["realized_pnl_usd_for_this_sale"] == D(200)
    pos = await position(db, iid)
    assert (pos["shares"], pos["avg_cost_usd"], pos["realized_pnl_usd"]) == (D(6), D(100), D(200))
    assert await balance(db) == D(9000 + 600)

    await sell(db, iid, 6, 90, 4)
    pos = await position(db, iid)
    assert (pos["shares"], pos["avg_cost_usd"], pos["realized_pnl_usd"]) == (D(0), D(0), D(140))


async def test_sell_more_than_owned_is_rejected_and_rolled_back(db):
    inst = await make_instrument(db)
    iid = inst["id"]
    await business.deposit(db, USER, currency="USD", amount=D(1000), executed_at=at(1))
    await buy(db, iid, 5, 100, 2)
    ops_before = await count_operations(db)

    with pytest.raises(AppError) as exc:
        await sell(db, iid, 6, 100, 3)
    assert exc.value.status == 422

    assert await count_operations(db) == ops_before
    assert await balance(db) == D(500)
    assert (await position(db, iid))["shares"] == D(5)


async def test_sell_without_position_is_rejected(db):
    inst = await make_instrument(db)
    with pytest.raises(AppError) as exc:
        await sell(db, inst["id"], 1, 100, 2)
    assert exc.value.status == 422


# ------------------------------------------------------------------- SPLIT


async def test_split(db):
    inst = await make_instrument(db)
    iid = inst["id"]
    await buy(db, iid, 10, 100, 2)
    await business.split_position(db, USER, instrument_id=iid, split_numerator=2, split_denominator=1, executed_at=at(3)
    )
    pos = await position(db, iid)
    assert (pos["shares"], pos["avg_cost_usd"]) == (D(20), D(50))


async def test_split_without_position_is_404(db):
    inst = await make_instrument(db)
    with pytest.raises(AppError) as exc:
        await business.split_position(db, USER, instrument_id=inst["id"], split_numerator=2, split_denominator=1
        )
    assert exc.value.status == 404


async def test_split_in_the_past_then_recalc(db):
    """Покупка после даты сплита: порядок исправляется пересчётом по журналу."""
    inst = await make_instrument(db)
    iid = inst["id"]
    await buy(db, iid, 10, 100, 1)
    await buy(db, iid, 5, 60, 10)  # реально после сплита (цена уже после деления)
    # сплит 2:1 был 5 января; сообщили о нём позже, когда уже были операции
    await business.split_position(db, USER, instrument_id=iid, split_numerator=2, split_denominator=1, executed_at=at(5)
    )
    await business.recalc_portfolio_positions(db, USER, instrument_id=iid)

    pos = await position(db, iid)
    # 10*2 = 20 акций по 50, затем 5 по 60 -> 25 акций, средняя (20*50 + 5*60) / 25 = 52
    assert (pos["shares"], pos["avg_cost_usd"]) == (D(25), D(52))


# --------------------------------------------------------------- DIVIDENDS


async def test_dividends(db):
    inst = await make_instrument(db)
    iid = inst["id"]
    await buy(db, iid, 10, 100, 2)

    await business.add_dividends(db, USER, instrument_id=iid, dividends_amount=D(5), currency="USD", executed_at=at(3)
    )
    result = await business.add_dividends(db, USER,
        instrument_id=iid,
        dividends_amount=D(9),
        currency="EUR",
        exchange_rate=D("0.9"),
        executed_at=at(4),
    )
    assert result["dividends_amount_usd"] == D(10)
    assert (await position(db, iid))["dividends_usd"] == D(15)
    assert await balance(db, "EUR") == D(9)


async def test_dividends_without_position_conflict(db):
    inst = await make_instrument(db)
    with pytest.raises(AppError) as exc:
        await business.add_dividends(db, USER, instrument_id=inst["id"], dividends_amount=D(5), currency="USD"
        )
    assert exc.value.status == 409
    assert await count_operations(db) == 0


async def test_dividends_on_closed_position_allowed(db):
    inst = await make_instrument(db)
    iid = inst["id"]
    await buy(db, iid, 1, 100, 2)
    await sell(db, iid, 1, 110, 3)
    await business.add_dividends(db, USER, instrument_id=iid, dividends_amount=D(1), currency="USD")
    pos = await position(db, iid)
    assert (pos["shares"], pos["dividends_usd"]) == (D(0), D(1))


# --------------------------------------------------------- DEPOSIT / WITHDRAW


async def test_withdrawal(db):
    await business.deposit(db, USER, currency="USD", amount=D(500))
    await business.withdrawal(db, USER, currency="USD", amount=D(200))
    assert await balance(db) == D(300)

    with pytest.raises(AppError) as exc:
        await business.withdrawal(db, USER, currency="EUR", amount=D(1), exchange_rate=D(1))
    assert exc.value.status == 404

    with pytest.raises(AppError) as exc:
        await business.get_balance_data(db, USER, "EUR")
    assert exc.value.status == 404


async def test_deposit_requires_rate_for_foreign_currency(db):
    with pytest.raises(AppError) as exc:
        await business.deposit(db, USER, currency="EUR", amount=D(10))
    assert exc.value.status == 400
    with pytest.raises(AppError) as exc:
        await business.deposit(db, USER, currency="USD", amount=None)
    assert exc.value.status == 400


# ------------------------------------------------------------------ CANCEL


async def test_cancel_buy_recalculates_position_and_balance(db):
    inst = await make_instrument(db)
    iid = inst["id"]
    await business.deposit(db, USER, currency="USD", amount=D(10000), executed_at=at(1))
    await buy(db, iid, 10, 100, 2)
    second = await buy(db, iid, 10, 120, 3)

    result = await business.cancel_action(db, USER, operation_id=second["operation"]["id"])
    assert result["canceled_operation"]["canceled"] is True

    pos = await position(db, iid)
    assert (pos["shares"], pos["avg_cost_usd"]) == (D(10), D(100))
    assert await balance(db) == D(9000)


async def test_cancel_only_operation_removes_position(db):
    inst = await make_instrument(db)
    iid = inst["id"]
    first = await buy(db, iid, 10, 100, 2)
    await business.cancel_action(db, USER, operation_id=first["operation"]["id"])
    assert await position(db, iid) is None
    assert await business.get_balance_data(db, USER) == []  # денежных операций не осталось


async def test_cancel_deposit_only_recalcs_balances(db):
    dep = await business.deposit(db, USER, currency="USD", amount=D(100))
    await business.deposit(db, USER, currency="USD", amount=D(50))
    await business.cancel_action(db, USER, operation_id=dep["operation"]["id"])
    assert await balance(db) == D(50)


async def test_cancel_buy_needed_by_sell_is_rejected_and_rolled_back(db):
    inst = await make_instrument(db)
    iid = inst["id"]
    await business.deposit(db, USER, currency="USD", amount=D(1000), executed_at=at(1))
    first = await buy(db, iid, 10, 10, 2)
    await sell(db, iid, 10, 12, 3)

    with pytest.raises(AppError) as exc:
        await business.cancel_action(db, USER, operation_id=first["operation"]["id"])
    assert exc.value.status == 422

    async with db.connection() as conn:
        op = await operations.search(conn, USER, instrument_id=iid)
    assert len(op) == 2  # ничего не отменено
    assert (await position(db, iid))["shares"] == D(0)
    assert await balance(db) == D(1020)


async def test_cancel_unknown_operation_is_404(db):
    with pytest.raises(AppError) as exc:
        await business.cancel_action(db, USER, operation_id="00000000-0000-0000-0000-000000000000")
    assert exc.value.status == 404


async def test_recalc_matches_live_calculation(db):
    inst = await make_instrument(db)
    iid = inst["id"]
    await business.deposit(db, USER, currency="USD", amount=D(100000), executed_at=at(1))
    await business.deposit(db, USER, currency="EUR", amount=D(5000), exchange_rate=D("0.92"), executed_at=at(1))
    await buy(db, iid, 10, 100, 2)
    await buy(db, iid, 7, "90.5", 3, currency="EUR", rate="0.92")
    await sell(db, iid, 5, 130, 4)
    await business.split_position(db, USER, instrument_id=iid, split_numerator=3, split_denominator=2, executed_at=at(5)
    )
    await business.add_dividends(db, USER, instrument_id=iid, dividends_amount=D("12.34"), currency="EUR", exchange_rate=D("0.92"), executed_at=at(6)
    )
    await sell(db, iid, 3, 80, 7)

    live = await position(db, iid)
    async with db.transaction() as conn:
        recalculated = await tech.recalc_portfolio_positions(conn, USER, iid)
        live_balances = await balances.list_all(conn, USER)
        recalculated_balances = await tech.recalc_balances(conn, USER)

    for field in ("shares", "avg_cost_usd", "realized_pnl_usd", "dividends_usd"):
        assert recalculated[field] == live[field], field
    assert {b["currency"]: b["cash_balance"] for b in live_balances} == {
        b["currency"]: b["cash_balance"] for b in recalculated_balances
    }


# ------------------------------------------------------------- INVEST IDEAS


async def test_invest_ideas_lifecycle(db):
    with pytest.raises(AppError) as exc:
        await business.add_invest_idea(db, USER, ticker="MSFT", company="Microsoft", invest_idea="cloud", target_weight=D(150)
        )
    assert exc.value.status == 422

    msft = await business.add_invest_idea(db, USER, ticker="msft", company="Microsoft", invest_idea="cloud", target_weight=D(15)
    )
    assert msft["ticker"] == "MSFT"

    with pytest.raises(AppError) as exc:  # дубликат тикера
        await business.add_invest_idea(db, USER, ticker="MSFT", company="Microsoft", invest_idea="x", target_weight=D(5)
        )
    assert exc.value.status == 422

    updated = await business.update_invest_idea(db, USER, instrument_id=msft["id"], invest_idea="cloud + AI", target_weight=D(20)
    )
    assert (updated["invest_idea"], updated["target_weight"]) == ("cloud + AI", D(20))

    archived = await business.archive_invest_idea(db, USER, instrument_id=msft["id"], invest_idea="archived: cloud + AI, thesis broken"
    )
    assert archived["target_weight"] == D(0)

    items = await business.get_instruments(db, USER)
    assert [i["ticker"] for i in items] == ["MSFT"]


async def test_update_unknown_instrument_is_404(db):
    with pytest.raises(AppError) as exc:
        await business.update_invest_idea(db, USER,
            instrument_id="00000000-0000-0000-0000-000000000000",
            invest_idea="x",
            target_weight=D(5),
        )
    assert exc.value.status == 404


async def test_get_operations_filters(db):
    inst = await make_instrument(db)
    iid = inst["id"]
    await business.deposit(db, USER, currency="USD", amount=D(1000), executed_at=at(1))
    first = await buy(db, iid, 1, 100, 2)
    await buy(db, iid, 2, 100, 3)
    await business.cancel_action(db, USER, operation_id=first["operation"]["id"])

    active = await business.get_operations(db, USER, instrument_id=iid)
    assert len(active) == 1
    all_ops = await business.get_operations(db, USER, instrument_id=iid, include_canceled=True)
    assert len(all_ops) == 2
    by_type = await business.get_operations(db, USER, operation_type_id=5)
    assert len(by_type) == 1
    by_window = await business.get_operations(db, USER, executed_after=at(3))
    assert [o["shares"] for o in by_window] == [D(2)]
    by_cash = await business.get_operations(db, USER, cash_over=D(150), cash_below=D(250))
    assert [o["shares"] for o in by_cash] == [D(2)]
