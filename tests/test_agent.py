import json
from pathlib import Path
from types import SimpleNamespace

from app.config import Settings
from app.llm.agent import Agent
from app.llm.history import HistoryStore
from app.llm.prompts import PromptBuilder
from app.llm.tools import build_registry

DOCS = Path(__file__).resolve().parents[1] / "documentation"
USER = 1


def make_settings(**overrides) -> Settings:
    return Settings(
        _env_file=None,
        telegram_bot_token="t",
        llm_api_key="k",
        llm_model="test/model",
        database_url="postgresql://unused",
        **overrides,
    )


def tool_call(call_id: str, name: str, args: dict):
    return SimpleNamespace(
        id=call_id, function=SimpleNamespace(name=name, arguments=json.dumps(args))
    )


def response(content: str | None = None, tool_calls=None):
    message = SimpleNamespace(content=content, tool_calls=tool_calls)
    return SimpleNamespace(choices=[SimpleNamespace(message=message)])


class FakeLLM:
    """Отдаёт заранее заданные ответы и запоминает запросы."""

    def __init__(self, responses):
        self._responses = list(responses)
        self.requests: list[dict] = []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    async def _create(self, **kwargs):
        self.requests.append({**kwargs, "messages": list(kwargs["messages"])})
        return self._responses.pop(0)


def make_agent(db, llm, settings=None):
    settings = settings or make_settings()
    return Agent(
        settings=settings,
        llm=llm,
        tools=build_registry(db, settings.tz),
        history=HistoryStore(db, settings.history_max_messages),
        prompts=PromptBuilder(DOCS),
    )


async def test_agent_executes_tool_calls_and_keeps_history(db):
    llm = FakeLLM(
        [
            response(tool_calls=[tool_call("c1", "deposit", {"currency": "USD", "amount": 1000})]),
            response("Пополнение на 1000 USD сохранено."),
            response("Баланс уже актуален."),
        ]
    )
    agent = make_agent(db, llm)

    answer = await agent.reply(1, USER, "Пополнил счёт на 1000 долларов")
    assert answer == "Пополнение на 1000 USD сохранено."

    balances = await _balances(db)
    assert balances == {"USD": "1000.00000000"}

    first = llm.requests[0]
    assert first["model"] == "test/model"
    assert first["messages"][0]["role"] == "system"
    assert any(t["function"]["name"] == "buy_position" for t in first["tools"])

    # второй запрос содержит результат tool
    tool_msg = llm.requests[1]["messages"][-1]
    assert tool_msg["role"] == "tool" and tool_msg["tool_call_id"] == "c1"
    assert json.loads(tool_msg["content"])["status"] == 200

    # следующее сообщение видит историю: user, assistant(tool_calls), tool, assistant
    await agent.reply(1, USER, "Ещё раз проверь")
    roles = [m["role"] for m in llm.requests[2]["messages"]]
    assert roles == ["system", "user", "assistant", "tool", "assistant", "user"]

    await agent.reset(1)
    assert await HistoryStore(db, 40).load(1) == []


async def test_agent_returns_tool_errors_to_model(db):
    llm = FakeLLM(
        [
            response(tool_calls=[tool_call("c1", "deposit", {"currency": "EUR", "amount": 5})]),
            response("Нужен курс EUR к USD."),
        ]
    )
    answer = await make_agent(db, llm).reply(1, USER, "Пополнил на 5 евро")
    assert answer == "Нужен курс EUR к USD."
    result = json.loads(llm.requests[1]["messages"][-1]["content"])
    assert result["status"] == 400
    assert await _balances(db) == {}


async def test_agent_stops_after_max_iterations(db):
    looping = [
        response(tool_calls=[tool_call(f"c{i}", "get_instruments", {})]) for i in range(5)
    ]
    llm = FakeLLM(looping)
    agent = make_agent(db, llm, make_settings(llm_max_tool_iterations=3))
    answer = await agent.reply(1, USER, "привет")
    assert "Не удалось завершить" in answer
    assert len(llm.requests) == 3


async def test_history_trim_starts_from_user_message(db):
    store = HistoryStore(db, max_messages=3)
    await store.append(
        1,
        [
            {"role": "user", "content": "a"},
            {"role": "assistant", "content": "", "tool_calls": [{"id": "x", "type": "function", "function": {"name": "n", "arguments": "{}"}}]},
            {"role": "tool", "tool_call_id": "x", "content": "{}"},
            {"role": "assistant", "content": "done"},
        ],
    )
    # лимит 3 отрезал бы начало цепочки; tool и assistant без user отбрасываются
    assert await store.load(1) == []


async def _balances(db) -> dict[str, str]:
    from app.services import business

    rows = await business.get_balance_data(db, USER)
    return {r["currency"]: str(r["cash_balance"]) for r in rows}
