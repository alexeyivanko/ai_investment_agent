import logging
from typing import Any, Awaitable, Callable

from aiogram import BaseMiddleware, F, Router
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command, CommandStart
from aiogram.types import Message, TelegramObject
from aiogram.utils.chat_action import ChatActionSender

from app.bot.utils import split_message, strip_html
from app.llm.agent import Agent

logger = logging.getLogger(__name__)

router = Router()

WELCOME = (
    "Я AI Investment Agent: веду учёт вашего портфеля и помогаю с инвестиционными идеями.\n\n"
    "Просто пишите сообщения, например:\n"
    "- «Пополнил счёт на 1000 USD»\n"
    "- «Купил 10 акций AAPL по 190»\n"
    "- «Покажи портфель»\n\n"
    "/reset - очистить контекст диалога (данные портфеля в БД не затрагиваются)."
)


class WhitelistMiddleware(BaseMiddleware):
    """Пропускает только пользователей из TELEGRAM_ALLOWED_USER_IDS."""

    def __init__(self, allowed_user_ids: set[int]):
        self._allowed = allowed_user_ids

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        if isinstance(event, Message) and event.chat.type != "private":
            return None  # портфель привязан к пользователю: работаем только в личных чатах
        user = getattr(event, "from_user", None)
        if user is None or user.id not in self._allowed:
            logger.warning("Отказано в доступе: user_id=%s", getattr(user, "id", None))
            if isinstance(event, Message):
                await event.answer("Доступ запрещён.")
            return None
        if isinstance(event, Message):
            text = event.text or ""
            logger.info(
                "Сообщение от user_id=%s: %s",
                user.id,
                text if text.startswith("/") else f"<текст, {len(text)} симв.>",
            )
        return await handler(event, data)


async def send_reply(message: Message, text: str) -> None:
    for chunk in split_message(text):
        try:
            await message.answer(chunk, parse_mode=ParseMode.HTML)
        except TelegramBadRequest:
            # модель выдала невалидную HTML-разметку: отправляем простым текстом
            await message.answer(strip_html(chunk), parse_mode=None)


@router.message(CommandStart())
async def on_start(message: Message) -> None:
    await message.answer(WELCOME)


@router.message(Command("reset"))
async def on_reset(message: Message, agent: Agent) -> None:
    await agent.reset(message.chat.id)
    await message.answer("Контекст диалога очищен. Данные портфеля сохранены.")


@router.message(F.text)
async def on_text(message: Message, agent: Agent) -> None:
    assert message.text is not None and message.from_user is not None
    try:
        async with ChatActionSender.typing(bot=message.bot, chat_id=message.chat.id):
            answer = await agent.reply(
                message.chat.id, message.from_user.id, message.text
            )
    except Exception:
        logger.exception("Ошибка обработки сообщения")
        await message.answer(
            "Не удалось обработать сообщение (ошибка сервиса или LLM). "
            "Проверьте, что операция не была сохранена, запросив портфель, и повторите попытку."
        )
        return
    await send_reply(message, answer)


@router.message()
async def on_other(message: Message) -> None:
    await message.answer("Поддерживаются только текстовые сообщения.")
