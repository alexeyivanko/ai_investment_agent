from decimal import Decimal
from typing import Any
from uuid import UUID

import asyncpg

_SELECT = """
SELECT p.instrument_id, i.ticker, i.company, p.shares, p.avg_cost_usd,
       p.realized_pnl_usd, p.dividends_usd, p.updated_at
FROM portfolio_positions p
JOIN instruments i ON i.id = p.instrument_id
"""


async def list_all(conn: asyncpg.Connection, user_id: int) -> list[dict[str, Any]]:
    rows = await conn.fetch(_SELECT + " WHERE p.user_id = $1 ORDER BY i.ticker", user_id)
    return [dict(r) for r in rows]


async def get(
    conn: asyncpg.Connection,
    user_id: int,
    instrument_id: UUID,
    for_update: bool = False,
) -> dict[str, Any] | None:
    if for_update:
        # блокируем строку позиции, не трогая instruments
        locked = await conn.fetchval(
            "SELECT instrument_id FROM portfolio_positions "
            "WHERE user_id = $1 AND instrument_id = $2 FOR UPDATE",
            user_id,
            instrument_id,
        )
        if locked is None:
            return None
    row = await conn.fetchrow(
        _SELECT + " WHERE p.user_id = $1 AND p.instrument_id = $2", user_id, instrument_id
    )
    return dict(row) if row else None


async def upsert(
    conn: asyncpg.Connection,
    user_id: int,
    instrument_id: UUID,
    shares: Decimal,
    avg_cost_usd: Decimal,
    realized_pnl_usd: Decimal,
    dividends_usd: Decimal,
) -> None:
    await conn.execute(
        """
        INSERT INTO portfolio_positions
            (user_id, instrument_id, shares, avg_cost_usd, realized_pnl_usd,
             dividends_usd, updated_at)
        VALUES ($1, $2, $3, $4, $5, $6, NOW())
        ON CONFLICT (instrument_id) DO UPDATE SET
            shares = EXCLUDED.shares,
            avg_cost_usd = EXCLUDED.avg_cost_usd,
            realized_pnl_usd = EXCLUDED.realized_pnl_usd,
            dividends_usd = EXCLUDED.dividends_usd,
            updated_at = NOW()
        """,
        user_id,
        instrument_id,
        shares,
        avg_cost_usd,
        realized_pnl_usd,
        dividends_usd,
    )


async def delete(conn: asyncpg.Connection, user_id: int, instrument_id: UUID) -> None:
    await conn.execute(
        "DELETE FROM portfolio_positions WHERE user_id = $1 AND instrument_id = $2",
        user_id,
        instrument_id,
    )
