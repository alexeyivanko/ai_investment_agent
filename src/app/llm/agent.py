import asyncio
import logging
from datetime import datetime, timezone
from typing import Any

from openai import AsyncOpenAI

from app.config import Settings
from app.llm.history import HistoryStore
from app.llm.prompts import PromptBuilder
from app.llm.tools import ToolRegistry

logger = logging.getLogger(__name__)


class Agent:
    """Цикл «сообщение пользователя -> LLM -> tool calls -> ответ»."""

    def __init__(
        self,
        settings: Settings,
        llm: AsyncOpenAI,
        tools: ToolRegistry,
        history: HistoryStore,
        prompts: PromptBuilder,
    ):
        self._settings = settings
        self._llm = llm
        self._tools = tools
        self._history = history
        self._prompts = prompts
        self._locks: dict[int, asyncio.Lock] = {}

    async def reset(self, chat_id: int) -> None:
        await self._history.clear(chat_id)

    async def reply(self, chat_id: int, user_id: int, text: str) -> str:
        """Ответ агента. chat_id — ключ истории диалога, user_id — владелец портфеля."""
        # Сообщения одного пользователя обрабатываются строго по очереди: иначе два
        # быстрых сообщения могут привести к двойной записи одной операции.
        lock = self._locks.setdefault(user_id, asyncio.Lock())
        async with lock:
            return await self._reply(chat_id, user_id, text)

    async def _reply(self, chat_id: int, user_id: int, text: str) -> str:
        settings = self._settings
        system = {
            "role": "system",
            "content": self._prompts.build(datetime.now(timezone.utc), settings.tz),
        }
        history = await self._history.load(chat_id)
        user_message = {"role": "user", "content": text}
        convo: list[dict[str, Any]] = [system, *history, user_message]
        new_messages: list[dict[str, Any]] = [user_message]
        final: str | None = None

        try:
            for _ in range(settings.llm_max_tool_iterations):
                response = await self._llm.chat.completions.create(
                    model=settings.llm_model,
                    messages=convo,
                    tools=self._tools.openai_specs(),
                    temperature=settings.llm_temperature,
                )
                message = response.choices[0].message

                if not message.tool_calls:
                    final = (message.content or "").strip() or "(модель вернула пустой ответ)"
                    break

                assistant = {
                    "role": "assistant",
                    "content": message.content or "",
                    "tool_calls": [
                        {
                            "id": call.id,
                            "type": "function",
                            "function": {
                                "name": call.function.name,
                                "arguments": call.function.arguments or "{}",
                            },
                        }
                        for call in message.tool_calls
                    ],
                }
                tool_messages = []
                for call in message.tool_calls:
                    logger.info("Tool call: %s", call.function.name)
                    logger.debug("Tool args: %s", call.function.arguments)
                    result = await self._tools.execute(
                        call.function.name, call.function.arguments, user_id
                    )
                    logger.debug("Tool result: %s", result)
                    tool_messages.append(
                        {"role": "tool", "tool_call_id": call.id, "content": result}
                    )
                # assistant и его tool-ответы сохраняются только вместе (целостная цепочка)
                convo.extend([assistant, *tool_messages])
                new_messages.extend([assistant, *tool_messages])
            else:
                final = (
                    f"Не удалось завершить запрос за {settings.llm_max_tool_iterations} шагов. "
                    "Попробуйте уточнить или разбить запрос на части."
                )

            new_messages.append({"role": "assistant", "content": final})
            return final
        finally:
            # Если LLM упала до каких-либо действий, диалог не засоряем. Если tools уже
            # выполнялись (возможны изменения в БД), история сохраняется обязательно.
            if final is not None or len(new_messages) > 1:
                try:
                    await self._history.append(chat_id, new_messages)
                except Exception:
                    logger.exception("Не удалось сохранить историю диалога")
