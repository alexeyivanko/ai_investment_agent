from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

import asyncpg

_SELECT = """
SELECT o.id, o.instrument_id, i.ticker, i.company,
       o.operation_type_id, t.operation AS operation_type,
       o.created_at, o.executed_at, o.shares, o.price_per_share,
       o.cash_amount, o.currency, o.exchange_rate,
       o.split_numerator, o.split_denominator, o.canceled
FROM operations o
JOIN operation_type t ON t.id = o.operation_type_id
LEFT JOIN instruments i ON i.id = o.instrument_id
"""


async def operation_type_exists(conn: asyncpg.Connection, operation_type_id: int) -> bool:
    return bool(
        await conn.fetchval(
            "SELECT 1 FROM operation_type WHERE id = $1", operation_type_id
        )
    )


async def insert(
    conn: asyncpg.Connection,
    user_id: int,
    *,
    instrument_id: UUID | None,
    operation_type_id: int,
    executed_at: datetime | None,
    shares: Decimal | None,
    price_per_share: Decimal | None,
    cash_amount: Decimal | None,
    currency: str | None,
    exchange_rate: Decimal | None,
    split_numerator: int | None,
    split_denominator: int | None,
) -> dict[str, Any]:
    new_id = await conn.fetchval(
        """
        INSERT INTO operations (
            user_id, instrument_id, operation_type_id, executed_at, shares,
            price_per_share, cash_amount, currency, exchange_rate,
            split_numerator, split_denominator
        ) VALUES ($1, $2, $3, COALESCE($4, NOW()), $5, $6, $7, $8, $9, $10, $11)
        RETURNING id
        """,
        user_id,
        instrument_id,
        operation_type_id,
        executed_at,
        shares,
        price_per_share,
        cash_amount,
        currency,
        exchange_rate,
        split_numerator,
        split_denominator,
    )
    row = await conn.fetchrow(_SELECT + " WHERE o.id = $1", new_id)
    return dict(row)


async def mark_canceled(
    conn: asyncpg.Connection, user_id: int, operation_id: UUID
) -> dict[str, Any] | None:
    updated = await conn.fetchval(
        "UPDATE operations SET canceled = TRUE WHERE id = $1 AND user_id = $2 RETURNING id",
        operation_id,
        user_id,
    )
    if updated is None:
        return None
    row = await conn.fetchrow(_SELECT + " WHERE o.id = $1", operation_id)
    return dict(row)


async def search(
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
    """Динамический запрос: в WHERE попадают только переданные фильтры."""
    conditions: list[str] = ["o.user_id = $1"]
    args: list[Any] = [user_id]

    def add(condition: str, value: Any) -> None:
        args.append(value)
        conditions.append(condition.format(n=len(args)))

    if not include_canceled:
        conditions.append("o.canceled = FALSE")
    if instrument_id is not None:
        add("o.instrument_id = ${n}", instrument_id)
    if operation_type_id is not None:
        add("o.operation_type_id = ${n}", operation_type_id)
    if created_after is not None:
        add("o.created_at >= ${n}", created_after)
    if created_before is not None:
        add("o.created_at <= ${n}", created_before)
    if executed_after is not None:
        add("o.executed_at >= ${n}", executed_after)
    if executed_before is not None:
        add("o.executed_at <= ${n}", executed_before)
    if shares is not None:
        add("o.shares = ${n}", shares)
    if price_per_share is not None:
        add("o.price_per_share = ${n}", price_per_share)
    if cash_over is not None:
        add("o.cash_amount >= ${n}", cash_over)
    if cash_below is not None:
        add("o.cash_amount <= ${n}", cash_below)
    if currency is not None:
        add("o.currency = ${n}", currency)

    sql = _SELECT + " WHERE " + " AND ".join(conditions)
    sql += " ORDER BY o.executed_at ASC, o.created_at ASC, o.id ASC"
    rows = await conn.fetch(sql, *args)
    return [dict(r) for r in rows]


async def cash_totals(conn: asyncpg.Connection, user_id: int) -> list[dict[str, Any]]:
    """Суммарное движение денежных средств по валютам (без отменённых операций)."""
    rows = await conn.fetch(
        """
        SELECT
            currency,
            SUM(
                CASE
                    WHEN operation_type_id IN (1, 6) THEN -cash_amount
                    WHEN operation_type_id IN (2, 3, 5) THEN cash_amount
                    ELSE 0
                END
            ) AS cash_balance
        FROM operations
        WHERE user_id = $1
          AND canceled = FALSE
          AND currency IS NOT NULL
        GROUP BY currency
        """,
        user_id,
    )
    return [dict(r) for r in rows]
