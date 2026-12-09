from typing import Any

from app.db import Database
from app.repositories import chat


class HistoryStore:
    """История диалога в БД (сообщения в формате OpenAI chat completions)."""

    def __init__(self, db: Database, max_messages: int):
        self._db = db
        self._max = max_messages

    async def load(self, chat_id: int) -> list[dict[str, Any]]:
        async with self._db.connection() as conn:
            messages = await chat.load_last(conn, chat_id, self._max)
        # Обрезка по лимиту могла разорвать цепочку assistant(tool_calls) -> tool:
        # начинаем историю с первого сообщения пользователя.
        start = next((i for i, m in enumerate(messages) if m.get("role") == "user"), len(messages))
        return messages[start:]

    async def append(self, chat_id: int, messages: list[dict[str, Any]]) -> None:
        async with self._db.connection() as conn:
            await chat.append(conn, chat_id, messages)

    async def clear(self, chat_id: int) -> None:
        async with self._db.connection() as conn:
            await chat.clear(conn, chat_id)
