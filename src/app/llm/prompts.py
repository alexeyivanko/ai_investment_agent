import re
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

_LINK_RE = re.compile(r"\[([^\]]+)\]\(https?://[^)]+\)")

_RUNTIME_RULES = """\
# Правила работы в этом приложении

Ты работаешь в Telegram-боте. Пользователь общается с тобой текстовыми сообщениями.
Тебе доступны функции (tools) для работы с БД портфеля: они соответствуют функциям,
описанным в сценариях ниже. Твоя память о портфеле — только БД, не история чата.

- Любые данные о позициях, балансах, операциях и инструментах получай только через tools.
  Не выдумывай `instrument_id` и `operation_id`: бери их из результатов tools.
- Любую операцию записи (buy_position, sell_position, split_position, add_dividends,
  deposit, withdrawal, cancel_action, add_instrument, add_invest_idea, update_invest_idea,
  archive_invest_idea, recalc_portfolio_positions) вызывай только после того, как все
  необходимые данные получены и, где это требуют сценарии, подтверждены пользователем.
- Никогда не сообщай, что операция сохранена, пока tool не вернул status 200.
  Если tool вернул ошибку (status 400, 404, 409, 422), объясни причину пользователю
  простыми словами и предложи, как её исправить. Не повторяй тот же вызов без изменений.
- Не вызывай tool записи повторно для одной и той же операции.
- Суммы, цены и курсы передавай числами. Даты передавай в формате ISO 8601
  (например, 2026-03-15 или 2026-03-15T14:30:00). Если пользователь не указал пояс,
  время считается в часовом поясе пользователя.
- `exchange_rate` — количество единиц валюты операции за 1 USD (сумма в USD = сумма / курс).
- У тебя нет доступа к инвестиционному счёту пользователя и к внешним сервисам, кроме
  возможностей самой модели. Если актуальных данных (котировки, курс, новости) у тебя нет,
  прямо скажи об этом и попроси пользователя сообщить значения. Не придумывай данные.

# Формат ответов (Telegram)

Отвечай на языке пользователя. Используй только следующую HTML-разметку Telegram:
<b>, <i>, <code>, <pre>. Не используй Markdown (никаких **, #, `, | таблиц).
Символы <, > и & в обычном тексте экранируй как &lt;, &gt; и &amp;.
Таблицы (например, таблицу портфеля) выводи внутри <pre>...</pre> выровненными колонками.
Списки оформляй строками с «- ». Отвечай компактно.
"""


def _strip_links(text: str) -> str:
    return _LINK_RE.sub(r"\1", text)


class PromptBuilder:
    """Собирает системный промпт: роль агента + сценарии + правила приложения."""

    def __init__(self, documentation_dir: Path):
        self._base = self._load(documentation_dir)

    @staticmethod
    def _load(documentation_dir: Path) -> str:
        parts: list[str] = []
        promt = documentation_dir / "AI" / "chatbot_promt.md"
        parts.append(_strip_links(promt.read_text(encoding="utf-8")).strip())

        use_cases = sorted((documentation_dir / "logic" / "use cases").glob("*.md"))
        if use_cases:
            parts.append(
                "# Сценарии работы с портфелем (use cases)\n\n"
                "Ниже описаны сценарии. Названия функций в них соответствуют доступным tools."
            )
            for path in use_cases:
                parts.append(_strip_links(path.read_text(encoding="utf-8")).strip())

        parts.append(_RUNTIME_RULES.strip())
        return "\n\n---\n\n".join(parts)

    def build(self, now: datetime, tz: ZoneInfo) -> str:
        local = now.astimezone(tz)
        context = (
            "# Текущий контекст\n\n"
            f"Текущие дата и время пользователя: {local:%Y-%m-%d %H:%M} ({tz.key}).\n"
            "Базовая валюта расчётов портфеля: USD."
        )
        return f"{self._base}\n\n---\n\n{context}"
