from decimal import Decimal
from typing import Any
from uuid import UUID

import asyncpg

_COLUMNS = "id, ticker, company, invest_idea, target_weight"


async def list_all(conn: asyncpg.Connection, user_id: int) -> list[dict[str, Any]]:
    rows = await conn.fetch(
        f"SELECT {_COLUMNS} FROM instruments WHERE user_id = $1 ORDER BY ticker", user_id
    )
    return [dict(r) for r in rows]


async def get_by_id(
    conn: asyncpg.Connection, user_id: int, instrument_id: UUID
) -> dict[str, Any] | None:
    row = await conn.fetchrow(
        f"SELECT {_COLUMNS} FROM instruments WHERE user_id = $1 AND id = $2",
        user_id,
        instrument_id,
    )
    return dict(row) if row else None


async def get_by_ticker(
    conn: asyncpg.Connection, user_id: int, ticker: str
) -> dict[str, Any] | None:
    row = await conn.fetchrow(
        f"SELECT {_COLUMNS} FROM instruments "
        "WHERE user_id = $1 AND upper(ticker) = upper($2)",
        user_id,
        ticker,
    )
    return dict(row) if row else None


async def insert(
    conn: asyncpg.Connection,
    user_id: int,
    ticker: str,
    company: str,
    invest_idea: str | None,
    target_weight: Decimal | None,
) -> dict[str, Any]:
    row = await conn.fetchrow(
        "INSERT INTO instruments (user_id, ticker, company, invest_idea, target_weight) "
        f"VALUES ($1, $2, $3, $4, $5) RETURNING {_COLUMNS}",
        user_id,
        ticker,
        company,
        invest_idea,
        target_weight,
    )
    return dict(row)


async def update(
    conn: asyncpg.Connection,
    user_id: int,
    instrument_id: UUID,
    invest_idea: str | None,
    target_weight: Decimal | None,
) -> dict[str, Any]:
    """Обновляет только переданные (не None) атрибуты."""
    row = await conn.fetchrow(
        "UPDATE instruments SET "
        "invest_idea = COALESCE($3, invest_idea), "
        "target_weight = COALESCE($4, target_weight) "
        f"WHERE user_id = $1 AND id = $2 RETURNING {_COLUMNS}",
        user_id,
        instrument_id,
        invest_idea,
        target_weight,
    )
    return dict(row)
