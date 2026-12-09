import json
from datetime import datetime
from zoneinfo import ZoneInfo

from app.llm.tools import _dt, build_registry

TZ = ZoneInfo("Europe/Moscow")
USER = 1001


async def call(registry, name, args):
    return json.loads(await registry.execute(name, json.dumps(args), USER))


async def test_tool_flow(db):
    registry = build_registry(db, TZ)
    assert {"buy_position", "sell_position", "get_operations", "cancel_action"} <= set(registry.names)

    idea = await call(
        registry,
        "add_invest_idea",
        {"ticker": "AAPL", "company": "Apple", "invest_idea": "x", "target_weight": 10},
    )
    assert idea["status"] == 200
    iid = idea["data"]["id"]

    assert (await call(registry, "deposit", {"currency": "USD", "amount": 1000}))["status"] == 200
    bought = await call(
        registry,
        "buy_position",
        {"instrument_id": iid, "shares": 2, "price_per_share": 100.5, "currency": "USD", "executed_at": "2026-02-01"},
    )
    assert bought["status"] == 200
    assert bought["data"]["position"]["avg_cost_usd"] == "100.5"
    executed_at = datetime.fromisoformat(bought["data"]["operation"]["executed_at"])
    assert executed_at == datetime(2026, 2, 1, 0, 0, tzinfo=TZ)  # дата без времени -> 00:00 пользователя

    positions = await call(registry, "get_portfolio_positions", {})
    assert positions["data"][0]["ticker"] == "AAPL"


async def test_tool_errors_are_returned_not_raised(db):
    registry = build_registry(db, TZ)

    unknown = await call(registry, "nope", {})
    assert unknown["status"] == 404

    bad_json = json.loads(await registry.execute("deposit", "{not json", USER))
    assert bad_json["status"] == 400

    missing = await call(registry, "deposit", {"currency": "USD"})
    assert missing["status"] == 400

    bad_number = await call(registry, "deposit", {"currency": "USD", "amount": "abc"})
    assert bad_number["status"] == 400

    bad_uuid = await call(registry, "get_portfolio_positions", {"instrument_id": "123"})
    assert bad_uuid["status"] == 400

    sell = await call(
        registry,
        "sell_position",
        {
            "instrument_id": "00000000-0000-0000-0000-000000000000",
            "shares": 1,
            "price_per_share": 1,
            "currency": "USD",
        },
    )
    assert sell["status"] == 404


def test_date_parsing_uses_user_timezone():
    assert _dt("d", "2026-03-15", TZ) == datetime(2026, 3, 15, 0, 0, tzinfo=TZ)
    assert _dt("d", "2026-03-15T14:30:00", TZ) == datetime(2026, 3, 15, 14, 30, tzinfo=TZ)
    assert _dt("d", "2026-03-15T14:30:00Z", TZ).utcoffset().total_seconds() == 0
    assert _dt("d", None, TZ) is None
