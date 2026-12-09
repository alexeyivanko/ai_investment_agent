"""Портфели разных пользователей (Telegram ID) полностью независимы."""

import json
from decimal import Decimal as D
from zoneinfo import ZoneInfo

import asyncpg
import pytest

from app.errors import AppError
from app.llm.tools import build_registry
from app.services import business

ALICE = 1001
BOB = 2002


async def setup_user(db, user, ticker="AAPL", deposit=1000):
    inst = await business.add_invest_idea(
        db, user, ticker=ticker, company=f"{ticker} Inc.", invest_idea="idea", target_weight=D(10)
    )
    await business.deposit(db, user, currency="USD", amount=D(deposit))
    return inst


async def test_same_ticker_for_different_users_and_separate_lists(db):
    a = await setup_user(db, ALICE)
    b = await setup_user(db, BOB)
    assert a["id"] != b["id"]

    assert [i["id"] for i in await business.get_instruments(db, ALICE)] == [a["id"]]
    assert [i["id"] for i in await business.get_instruments(db, BOB)] == [b["id"]]

    with pytest.raises(AppError) as exc:  # дубликат внутри одного портфеля по-прежнему запрещён
        await setup_user(db, ALICE)
    assert exc.value.status == 422


async def test_balances_positions_and_operations_are_separate(db):
    a = await setup_user(db, ALICE, deposit=1000)
    b = await setup_user(db, BOB, deposit=500)

    await business.buy_position(
        db, ALICE, instrument_id=a["id"], shares=D(5), price_per_share=D(100), currency="USD"
    )

    assert (await business.get_balance_data(db, ALICE, "USD"))[0]["cash_balance"] == D(500)
    assert (await business.get_balance_data(db, BOB, "USD"))[0]["cash_balance"] == D(500)

    assert len(await business.get_portfolio_positions(db, ALICE)) == 1
    assert await business.get_portfolio_positions(db, BOB) == []
    assert await business.get_portfolio_positions(db, BOB, a["id"]) == []

    assert len(await business.get_operations(db, ALICE)) == 2  # deposit + buy
    assert len(await business.get_operations(db, BOB)) == 1  # deposit

    # у Боба на балансе нет USD-ордера Алисы, а покупка отражается только у неё
    await business.buy_position(
        db, BOB, instrument_id=b["id"], shares=D(1), price_per_share=D(10), currency="USD"
    )
    assert (await business.get_balance_data(db, ALICE, "USD"))[0]["cash_balance"] == D(500)
    assert (await business.get_balance_data(db, BOB, "USD"))[0]["cash_balance"] == D(490)


async def test_user_cannot_touch_foreign_instrument_or_operation(db):
    a = await setup_user(db, ALICE)
    await setup_user(db, BOB)
    bought = await business.buy_position(
        db, ALICE, instrument_id=a["id"], shares=D(1), price_per_share=D(10), currency="USD"
    )

    with pytest.raises(AppError) as exc:  # покупка по чужому instrument_id
        await business.buy_position(
            db, BOB, instrument_id=a["id"], shares=D(1), price_per_share=D(10), currency="USD"
        )
    assert exc.value.status == 404

    with pytest.raises(AppError) as exc:  # отмена чужой операции
        await business.cancel_action(db, BOB, operation_id=bought["operation"]["id"])
    assert exc.value.status == 404

    with pytest.raises(AppError) as exc:  # правка чужой инвестиционной идеи
        await business.update_invest_idea(
            db, BOB, instrument_id=a["id"], invest_idea="hack", target_weight=D(50)
        )
    assert exc.value.status == 404

    # у Алисы всё на месте
    assert (await business.get_portfolio_positions(db, ALICE, a["id"]))[0]["shares"] == D(1)


async def test_cancel_recalculates_only_own_balances(db):
    a = await setup_user(db, ALICE, deposit=1000)
    await setup_user(db, BOB, deposit=300)
    bought = await business.buy_position(
        db, ALICE, instrument_id=a["id"], shares=D(2), price_per_share=D(100), currency="USD"
    )
    await business.cancel_action(db, ALICE, operation_id=bought["operation"]["id"])

    assert (await business.get_balance_data(db, ALICE, "USD"))[0]["cash_balance"] == D(1000)
    assert (await business.get_balance_data(db, BOB, "USD"))[0]["cash_balance"] == D(300)


async def test_database_rejects_cross_user_references(db):
    """Составные внешние ключи не дают привязать операцию к чужому инструменту."""
    a = await setup_user(db, ALICE)
    async with db.connection() as conn:
        with pytest.raises(asyncpg.ForeignKeyViolationError):
            await conn.execute(
                "INSERT INTO operations (user_id, instrument_id, operation_type_id, shares, "
                "price_per_share, cash_amount, currency) VALUES ($1, $2, 1, 1, 1, 1, 'USD')",
                BOB,
                a["id"],
            )


async def test_tools_use_the_calling_users_portfolio(db):
    registry = build_registry(db, ZoneInfo("UTC"))

    async def call(user, name, args):
        return json.loads(await registry.execute(name, json.dumps(args), user))

    await call(ALICE, "deposit", {"currency": "USD", "amount": 100})
    alice_balances = await call(ALICE, "get_balance_data", {})
    bob_balances = await call(BOB, "get_balance_data", {})
    assert alice_balances["data"][0]["cash_balance"] == "100"
    assert bob_balances == {"status": 200, "data": []}
