from decimal import Decimal
from typing import Any

import asyncpg


async def list_all(conn: asyncpg.Connection, user_id: int) -> list[dict[str, Any]]:
    rows = await conn.fetch(
        "SELECT currency, cash_balance, updated_at "
        "FROM portfolio_cash_balances WHERE user_id = $1 ORDER BY currency",
        user_id,
    )
    return [dict(r) for r in rows]


async def get(conn: asyncpg.Connection, user_id: int, currency: str) -> dict[str, Any] | None:
    row = await conn.fetchrow(
        "SELECT currency, cash_balance, updated_at "
        "FROM portfolio_cash_balances WHERE user_id = $1 AND currency = $2",
        user_id,
        currency,
    )
    return dict(row) if row else None


async def add_amount(
    conn: asyncpg.Connection, user_id: int, currency: str, amount: Decimal
) -> None:
    """Создаёт запись или прибавляет amount (со знаком) к текущему остатку."""
    await conn.execute(
        """
        INSERT INTO portfolio_cash_balances (user_id, currency, cash_balance, updated_at)
        VALUES ($1, $2, $3, NOW())
        ON CONFLICT (user_id, currency) DO UPDATE SET
            cash_balance = portfolio_cash_balances.cash_balance + EXCLUDED.cash_balance,
            updated_at = NOW()
        """,
        user_id,
        currency,
        amount,
    )


async def clear(conn: asyncpg.Connection, user_id: int) -> None:
    await conn.execute("DELETE FROM portfolio_cash_balances WHERE user_id = $1", user_id)
