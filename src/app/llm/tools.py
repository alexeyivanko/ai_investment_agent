"""Реестр tools для LLM: JSON-схемы + обработчики, вызывающие services."""

import json
import logging
from dataclasses import dataclass
from datetime import date, datetime, time
from decimal import Decimal, InvalidOperation
from typing import Any, Awaitable, Callable
from uuid import UUID
from zoneinfo import ZoneInfo

from app.db import Database
from app.errors import AppError, bad_request
from app.services import business

logger = logging.getLogger(__name__)

MAX_OPERATIONS_IN_RESULT = 200

Handler = Callable[[int, dict[str, Any]], Awaitable[Any]]


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    parameters: dict[str, Any]
    handler: Handler

    def to_openai(self) -> dict[str, Any]:
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.parameters,
            },
        }


# ------------------------------------------------------------- serialization


def to_jsonable(value: Any) -> Any:
    if isinstance(value, Decimal):
        text = format(value, "f")
        if "." in text:
            text = text.rstrip("0").rstrip(".")
        return text or "0"
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, dict):
        return {k: to_jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [to_jsonable(v) for v in value]
    return value


# ------------------------------------------------------------------- parsing


def _dec(name: str, value: Any) -> Decimal | None:
    if value is None or value == "":
        return None
    try:
        result = Decimal(str(value).strip())
    except InvalidOperation:
        raise bad_request(f"Параметр {name}: некорректное число {value!r}") from None
    if not result.is_finite():
        raise bad_request(f"Параметр {name}: некорректное число {value!r}")
    return result


def _int(name: str, value: Any) -> int | None:
    if value is None or value == "":
        return None
    try:
        number = Decimal(str(value).strip())
    except InvalidOperation:
        raise bad_request(f"Параметр {name}: некорректное целое число {value!r}") from None
    if number != number.to_integral():
        raise bad_request(f"Параметр {name}: нужно целое число, получено {value!r}")
    return int(number)


def _uuid(name: str, value: Any) -> UUID | None:
    if value is None or value == "":
        return None
    try:
        return UUID(str(value).strip())
    except ValueError:
        raise bad_request(f"Параметр {name}: некорректный UUID {value!r}") from None


def _str(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _dt(name: str, value: Any, tz: ZoneInfo) -> datetime | None:
    """ISO-дата или дата-время. Только дата -> 00:00. Без пояса -> пояс пользователя."""
    if value is None or value == "":
        return None
    text = str(value).strip()
    try:
        if len(text) == 10:
            return datetime.combine(date.fromisoformat(text), time(0, 0), tzinfo=tz)
        parsed = datetime.fromisoformat(text)
    except ValueError:
        raise bad_request(f"Параметр {name}: некорректная дата {value!r}, нужен формат ISO 8601") from None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=tz)


# --------------------------------------------------------------- schema bits


def _obj(properties: dict[str, Any], required: tuple[str, ...] = ()) -> dict[str, Any]:
    return {"type": "object", "properties": properties, "required": list(required)}


def _p(type_: str, description: str) -> dict[str, Any]:
    return {"type": type_, "description": description}


_ID = _p("string", "UUID компании (instrument_id), полученный из get_instruments или get_portfolio_positions")
_EXECUTED_AT = _p(
    "string", "Дата и время исполнения в ISO 8601 (2026-03-15 или 2026-03-15T14:30:00). Если не указано, берётся текущее время"
)
_CURRENCY = _p("string", "Трёхбуквенный код валюты, например USD, EUR")
_RATE = _p(
    "number",
    "Курс: сколько единиц валюты операции в 1 USD. Обязателен для валюты, отличной от USD",
)


# ------------------------------------------------------------------ registry


class ToolRegistry:
    def __init__(self, tools: list[ToolSpec]):
        self._tools = {t.name: t for t in tools}

    def openai_specs(self) -> list[dict[str, Any]]:
        return [t.to_openai() for t in self._tools.values()]

    @property
    def names(self) -> list[str]:
        return list(self._tools)

    async def execute(self, name: str, raw_arguments: str | None, user_id: int) -> str:
        """Выполняет tool от имени пользователя и возвращает JSON-строку для сообщения role=tool."""
        tool = self._tools.get(name)
        if tool is None:
            return self._dump({"status": 404, "error": f"Неизвестная функция: {name}"})
        try:
            args = json.loads(raw_arguments) if raw_arguments and raw_arguments.strip() else {}
            if not isinstance(args, dict):
                raise bad_request("Аргументы функции должны быть JSON-объектом")
            data = await tool.handler(user_id, args)
            return self._dump({"status": 200, "data": data})
        except json.JSONDecodeError:
            return self._dump({"status": 400, "error": "Аргументы функции не являются корректным JSON"})
        except AppError as exc:
            logger.info("Tool %s вернул ошибку: %s", name, exc)
            return self._dump({"status": exc.status, "error": exc.message})
        except Exception:
            logger.exception("Tool %s завершился неожиданной ошибкой", name)
            return self._dump({"status": 500, "error": "Внутренняя ошибка сервиса"})

    @staticmethod
    def _dump(payload: dict[str, Any]) -> str:
        return json.dumps(to_jsonable(payload), ensure_ascii=False)


def build_registry(db: Database, tz: ZoneInfo) -> ToolRegistry:
    def dt(name: str, a: dict[str, Any]) -> datetime | None:
        return _dt(name, a.get(name), tz)

    async def get_instruments(uid, a):
        return await business.get_instruments(db, uid)

    async def get_portfolio_positions(uid, a):
        return await business.get_portfolio_positions(db, uid, _uuid("instrument_id", a.get("instrument_id")))

    async def get_balance_data(uid, a):
        return await business.get_balance_data(db, uid, _str(a.get("currency")))

    async def get_operations(uid, a):
        rows = await business.get_operations(
            db,
            uid,
            instrument_id=_uuid("instrument_id", a.get("instrument_id")),
            operation_type_id=_int("operation_type_id", a.get("operation_type_id")),
            created_after=dt("created_after", a),
            created_before=dt("created_before", a),
            executed_after=dt("executed_after", a),
            executed_before=dt("executed_before", a),
            shares=_dec("shares", a.get("shares")),
            price_per_share=_dec("price_per_share", a.get("price_per_share")),
            cash_over=_dec("cash_over", a.get("cash_over")),
            cash_below=_dec("cash_below", a.get("cash_below")),
            currency=_str(a.get("currency")),
            include_canceled=bool(a.get("include_canceled", False)),
        )
        if len(rows) > MAX_OPERATIONS_IN_RESULT:
            return {
                "total_found": len(rows),
                "note": f"Показаны последние {MAX_OPERATIONS_IN_RESULT} операций, сузьте фильтры",
                "operations": rows[-MAX_OPERATIONS_IN_RESULT:],
            }
        return rows

    async def add_instrument(uid, a):
        return await business.add_instrument(
            db,
            uid,
            ticker=_str(a.get("ticker")),
            company=_str(a.get("company")),
            invest_idea=_str(a.get("invest_idea")),
            target_weight=_dec("target_weight", a.get("target_weight")),
        )

    async def add_invest_idea(uid, a):
        return await business.add_invest_idea(
            db,
            uid,
            ticker=_str(a.get("ticker")),
            company=_str(a.get("company")),
            invest_idea=_str(a.get("invest_idea")),
            target_weight=_dec("target_weight", a.get("target_weight")),
        )

    async def update_invest_idea(uid, a):
        return await business.update_invest_idea(
            db,
            uid,
            instrument_id=_uuid("instrument_id", a.get("instrument_id")),
            invest_idea=_str(a.get("invest_idea")),
            target_weight=_dec("target_weight", a.get("target_weight")),
        )

    async def archive_invest_idea(uid, a):
        return await business.archive_invest_idea(
            db,
            uid,
            instrument_id=_uuid("instrument_id", a.get("instrument_id")),
            invest_idea=_str(a.get("invest_idea")),
        )

    def _trade_kwargs(a: dict[str, Any]) -> dict[str, Any]:
        return dict(
            instrument_id=_uuid("instrument_id", a.get("instrument_id")),
            shares=_dec("shares", a.get("shares")),
            price_per_share=_dec("price_per_share", a.get("price_per_share")),
            full_price=_dec("full_price", a.get("full_price")),
            executed_at=dt("executed_at", a),
            currency=_str(a.get("currency")),
            exchange_rate=_dec("exchange_rate", a.get("exchange_rate")),
        )

    async def buy_position(uid, a):
        return await business.buy_position(db, uid, **_trade_kwargs(a))

    async def sell_position(uid, a):
        return await business.sell_position(db, uid, **_trade_kwargs(a))

    async def split_position(uid, a):
        return await business.split_position(
            db,
            uid,
            instrument_id=_uuid("instrument_id", a.get("instrument_id")),
            split_numerator=_int("split_numerator", a.get("split_numerator")),
            split_denominator=_int("split_denominator", a.get("split_denominator")),
            executed_at=dt("executed_at", a),
        )

    async def add_dividends(uid, a):
        return await business.add_dividends(
            db,
            uid,
            instrument_id=_uuid("instrument_id", a.get("instrument_id")),
            dividends_amount=_dec("dividends_amount", a.get("dividends_amount")),
            currency=_str(a.get("currency")),
            executed_at=dt("executed_at", a),
            exchange_rate=_dec("exchange_rate", a.get("exchange_rate")),
        )

    async def deposit(uid, a):
        return await business.deposit(
            db,
            uid,
            currency=_str(a.get("currency")),
            amount=_dec("amount", a.get("amount")),
            executed_at=dt("executed_at", a),
            exchange_rate=_dec("exchange_rate", a.get("exchange_rate")),
        )

    async def withdrawal(uid, a):
        return await business.withdrawal(
            db,
            uid,
            currency=_str(a.get("currency")),
            amount=_dec("amount", a.get("amount")),
            executed_at=dt("executed_at", a),
            exchange_rate=_dec("exchange_rate", a.get("exchange_rate")),
        )

    async def cancel_action(uid, a):
        return await business.cancel_action(db, uid, operation_id=_uuid("operation_id", a.get("operation_id")))

    async def recalc_portfolio_positions(uid, a):
        return await business.recalc_portfolio_positions(db, uid, instrument_id=_uuid("instrument_id", a.get("instrument_id"))
        )

    trade_props = {
        "instrument_id": _ID,
        "shares": _p("number", "Количество акций"),
        "price_per_share": _p("number", "Цена одной акции в валюте сделки"),
        "full_price": _p("number", "Общая сумма сделки в валюте сделки (с учётом комиссии)"),
        "executed_at": _EXECUTED_AT,
        "currency": _CURRENCY,
        "exchange_rate": _RATE,
    }
    trade_note = (
        "Нужны минимум два из трёх параметров shares, price_per_share, full_price: "
        "третий рассчитывается автоматически."
    )

    tools = [
        ToolSpec(
            "get_instruments",
            "Список инструментов (компаний) с инвестиционными идеями и целевыми весами в портфеле.",
            _obj({}),
            get_instruments,
        ),
        ToolSpec(
            "get_portfolio_positions",
            "Текущие позиции портфеля: количество акций, средняя цена (USD), реализованная прибыль и дивиденды. "
            "Без instrument_id возвращает все позиции. Закрытая позиция имеет shares = 0.",
            _obj({"instrument_id": _ID}),
            get_portfolio_positions,
        ),
        ToolSpec(
            "get_balance_data",
            "Денежные остатки на счёте по валютам. Можно указать валюту.",
            _obj({"currency": _CURRENCY}),
            get_balance_data,
        ),
        ToolSpec(
            "get_operations",
            "Поиск операций по атрибутам (все фильтры необязательны). Типы операций: "
            "1 BUY, 2 SELL, 3 DIVIDENDS, 4 SPLIT, 5 DEPOSIT, 6 WITHDRAWAL. "
            "По умолчанию отменённые операции не возвращаются.",
            _obj(
                {
                    "instrument_id": _ID,
                    "operation_type_id": _p("integer", "Тип операции: 1 BUY, 2 SELL, 3 DIVIDENDS, 4 SPLIT, 5 DEPOSIT, 6 WITHDRAWAL"),
                    "created_after": _p("string", "Создана не раньше (ISO 8601)"),
                    "created_before": _p("string", "Создана не позже (ISO 8601)"),
                    "executed_after": _p("string", "Исполнена не раньше (ISO 8601)"),
                    "executed_before": _p("string", "Исполнена не позже (ISO 8601)"),
                    "shares": _p("number", "Точное количество акций"),
                    "price_per_share": _p("number", "Точная цена акции"),
                    "cash_over": _p("number", "Сумма операции не меньше"),
                    "cash_below": _p("number", "Сумма операции не больше"),
                    "currency": _CURRENCY,
                    "include_canceled": _p("boolean", "Включить отменённые операции (по умолчанию false)"),
                }
            ),
            get_operations,
        ),
        ToolSpec(
            "add_instrument",
            "Добавить компанию в список инструментов (например, если купленной акции в нём нет). "
            "target_weight строго больше 0 и меньше 100.",
            _obj(
                {
                    "ticker": _p("string", "Тикер"),
                    "company": _p("string", "Общеизвестное название компании"),
                    "invest_idea": _p("string", "Описание инвестиционной идеи или причина инвестиции"),
                    "target_weight": _p("number", "Целевой процент в портфеле"),
                },
                ("ticker", "company", "invest_idea", "target_weight"),
            ),
            add_instrument,
        ),
        ToolSpec(
            "add_invest_idea",
            "Создать новую инвестиционную идею (инструмент с целевым весом 1..100). "
            "Перед вызовом проверь через get_instruments, что сумма целевых весов не превысит 100.",
            _obj(
                {
                    "ticker": _p("string", "Тикер"),
                    "company": _p("string", "Общеизвестное название компании"),
                    "invest_idea": _p("string", "Подробное описание идеи, достаточное для восстановления контекста"),
                    "target_weight": _p("number", "Целевой процент в портфеле, от 1 до 100"),
                },
                ("ticker", "company", "invest_idea", "target_weight"),
            ),
            add_invest_idea,
        ),
        ToolSpec(
            "update_invest_idea",
            "Обновить инвестиционную идею и целевой вес существующего инструмента (после подтверждения пользователем).",
            _obj(
                {
                    "instrument_id": _ID,
                    "invest_idea": _p("string", "Новое описание идеи"),
                    "target_weight": _p("number", "Новый целевой процент, от 1 до 100"),
                },
                ("instrument_id", "invest_idea", "target_weight"),
            ),
            update_invest_idea,
        ),
        ToolSpec(
            "archive_invest_idea",
            "Архивировать инвестиционную идею: сохраняет архивный текст (идея + причина отказа + дата) "
            "и обнуляет целевой вес.",
            _obj(
                {
                    "instrument_id": _ID,
                    "invest_idea": _p("string", "Архивный текст: исходная идея, причина отказа, дата отказа"),
                },
                ("instrument_id", "invest_idea"),
            ),
            archive_invest_idea,
        ),
        ToolSpec(
            "buy_position",
            "Зафиксировать покупку акций: создаёт операцию BUY, списывает деньги с баланса, пересчитывает "
            "позицию и среднюю цену. " + trade_note,
            _obj(trade_props, ("instrument_id", "currency")),
            buy_position,
        ),
        ToolSpec(
            "sell_position",
            "Зафиксировать продажу акций: создаёт операцию SELL, зачисляет деньги на баланс, "
            "уменьшает позицию и считает реализованную прибыль. " + trade_note,
            _obj(trade_props, ("instrument_id", "currency")),
            sell_position,
        ),
        ToolSpec(
            "split_position",
            "Зафиксировать сплит акций: новое количество = старое * split_numerator / split_denominator. "
            "Если после даты сплита уже есть операции с этой акцией, затем вызови recalc_portfolio_positions.",
            _obj(
                {
                    "instrument_id": _ID,
                    "split_numerator": _p("integer", "Числитель сплита (например, 2 для сплита 2 к 1)"),
                    "split_denominator": _p("integer", "Знаменатель сплита (например, 1 для сплита 2 к 1)"),
                    "executed_at": _EXECUTED_AT,
                },
                ("instrument_id", "split_numerator", "split_denominator"),
            ),
            split_position,
        ),
        ToolSpec(
            "add_dividends",
            "Зафиксировать начисление дивидендов по акции (позиция должна существовать, в т.ч. закрытая).",
            _obj(
                {
                    "instrument_id": _ID,
                    "dividends_amount": _p("number", "Сумма дивидендов в валюте начисления"),
                    "currency": _CURRENCY,
                    "executed_at": _EXECUTED_AT,
                    "exchange_rate": _RATE,
                },
                ("instrument_id", "dividends_amount", "currency"),
            ),
            add_dividends,
        ),
        ToolSpec(
            "deposit",
            "Зафиксировать пополнение инвестиционного счёта.",
            _obj(
                {
                    "currency": _CURRENCY,
                    "amount": _p("number", "Сумма пополнения"),
                    "executed_at": _EXECUTED_AT,
                    "exchange_rate": _RATE,
                },
                ("currency", "amount"),
            ),
            deposit,
        ),
        ToolSpec(
            "withdrawal",
            "Зафиксировать вывод средств со счёта.",
            _obj(
                {
                    "currency": _CURRENCY,
                    "amount": _p("number", "Сумма вывода"),
                    "executed_at": _EXECUTED_AT,
                    "exchange_rate": _RATE,
                },
                ("currency", "amount"),
            ),
            withdrawal,
        ),
        ToolSpec(
            "cancel_action",
            "Отменить операцию по её id (после подтверждения пользователем) и пересчитать балансы и позицию. "
            "Для исправления операции: отмени ошибочную, затем создай новую.",
            _obj({"operation_id": _p("string", "UUID операции из get_operations")}, ("operation_id",)),
            cancel_action,
        ),
        ToolSpec(
            "recalc_portfolio_positions",
            "Полностью пересчитать позицию по журналу операций (например, после сплита, "
            "если есть операции после его даты).",
            _obj({"instrument_id": _ID}, ("instrument_id",)),
            recalc_portfolio_positions,
        ),
    ]
    return ToolRegistry(tools)
