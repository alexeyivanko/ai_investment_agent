import json
from typing import Any

import asyncpg


async def load_last(conn: asyncpg.Connection, chat_id: int, limit: int) -> list[dict[str, Any]]:
    rows = await conn.fetch(
        "SELECT message FROM ("
        "  SELECT id, message FROM chat_messages "
        "  WHERE chat_id = $1 ORDER BY id DESC LIMIT $2"
        ") t ORDER BY id ASC",
        chat_id,
        limit,
    )
    return [json.loads(r["message"]) for r in rows]


async def append(conn: asyncpg.Connection, chat_id: int, messages: list[dict[str, Any]]) -> None:
    if not messages:
        return
    async with conn.transaction():
        for message in messages:
            await conn.execute(
                "INSERT INTO chat_messages (chat_id, message) VALUES ($1, $2::jsonb)",
                chat_id,
                json.dumps(message, ensure_ascii=False),
            )


async def clear(conn: asyncpg.Connection, chat_id: int) -> None:
    await conn.execute("DELETE FROM chat_messages WHERE chat_id = $1", chat_id)
