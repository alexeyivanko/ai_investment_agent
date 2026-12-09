from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from app.bot.utils import split_message, strip_html
from app.llm.prompts import PromptBuilder

DOCS = Path(__file__).resolve().parents[1] / "documentation"


def test_system_prompt_contains_role_use_cases_and_rules():
    prompt = PromptBuilder(DOCS).build(
        datetime(2026, 3, 15, 9, 0, tzinfo=timezone.utc), ZoneInfo("Europe/Moscow")
    )
    assert "AI Investment Agent" in prompt
    assert "# BUY" in prompt and "# CANCEL & CORRECTION" in prompt
    assert "https://github.com" not in prompt  # ссылки на документацию вырезаны
    assert "buy_position" in prompt  # названия функций остаются
    assert "2026-03-15 12:00" in prompt  # время в часовом поясе пользователя


def test_split_message_respects_limit_and_keeps_content():
    text = "\n".join(f"line {i} " + "x" * 50 for i in range(400))
    chunks = split_message(text, limit=1000)
    assert all(len(c) <= 1000 for c in chunks)
    assert "\n".join(chunks) == text

    assert split_message("   ") == []
    assert split_message("a" * 2500, limit=1000) == ["a" * 1000, "a" * 1000, "a" * 500]


def test_strip_html():
    assert strip_html("<b>AAPL</b> &lt;5% &amp; ok<pre>x</pre>") == "AAPL <5% & ok" + "x"
