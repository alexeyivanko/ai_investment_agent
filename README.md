# ai_investment_agent

Программная оболочка для БД, в которой инвестиционный ИИ-агент должен хранить свои инвестиционные идеи и портфель пользователя (балансы, активы).
Описание всех функций и use case собрано в отдельных .md в каталоге /documentation

## Documentation

Папка Documentation содержит описание всех функций, логики и промты для агентов.
Сервис делится на крупные части:
   - ИИ инвестиционного агента, ведущего портфель пользователя и отвечающего на инвестиционные вопросы
   - системы сбора и анализа данных из соцсетей

### ИИ инвестиционный агент
   /documentation/AI/chatbot_promt.md - промт для агента взаимодействия с пользователем
   /documentation/logic/functions/ - описания функций в разбивке по business и tech. Слой business функций доступен ИИ-агенту. Слой tech функций не обладает ограничениями и не должен вызываться агентом напрямую.
   /documentation/logic/use cases/ - описание сценариев работы ИИ-агента

### Система сбора и анализа данных соцсетей


## Сервис

Python-сервис (Docker + PostgreSQL): Telegram-бот и LLM-агент. Агент ведёт диалог с пользователем и через tool calling вызывает
бизнес-функции из `documentation/logic/functions`. Системный промпт собирается из `documentation/AI/chatbot_promt.md` и `documentation/logic/use cases`.

```mermaid
flowchart LR
    User[Telegram] --> Bot[aiogram bot]
    Bot --> Agent[Agent loop]
    Agent --> LLM[OpenAI-compatible API]
    Agent --> Tools[Tools] --> Services[services] --> DB[(PostgreSQL)]
```

### Запуск

1. `cp .env.example .env` и заполнить: `TELEGRAM_BOT_TOKEN`, `TELEGRAM_ALLOWED_USER_IDS`, `LLM_API_KEY`, `LLM_MODEL`
   (при необходимости `LLM_BASE_URL` для другого провайдера).
2. `docker compose up -d --build`
3. Логи: `docker compose logs -f app`

Миграции из каталога `migrations/` применяются автоматически при старте. Бот отвечает только пользователям
из `TELEGRAM_ALLOWED_USER_IDS` (узнать свой ID можно у @userinfobot).

### Конфигурация

Все параметры задаются через переменные окружения (см. `.env.example`): токен бота и whitelist, `LLM_BASE_URL`, `LLM_API_KEY`,
`LLM_MODEL`, `LLM_TEMPERATURE`, `LLM_TIMEOUT`, `LLM_MAX_TOOL_ITERATIONS`, заголовки OpenRouter (`LLM_HTTP_REFERER`, `LLM_APP_TITLE`),
параметры БД, `LOG_LEVEL`, `HISTORY_MAX_MESSAGES`, `APP_TIMEZONE`.

### Тесты

```
docker compose --profile test run --rm test
```

Тесты используют отдельную БД `investment_test` на том же сервере PostgreSQL.

### Структура

- `migrations/` - SQL-миграции (`001_init.sql` - DDL из `documentation/DDL.sql`, `002_chat_messages.sql` - история диалога, `003_user_id.sql` - разделение портфелей по пользователям)
- `src/app/services/` - бизнес- и технические функции (не зависят от LLM и Telegram)
- `src/app/llm/` - клиент LLM, промпты, реестр tools, цикл агента
- `src/app/bot/` - Telegram-бот (aiogram, long polling)
- `tests/` - pytest

### Допущения

- `exchange_rate` - количество единиц валюты за 1 USD, сумма в USD = сумма / курс.
- Портфели раздельные: во всех таблицах есть `user_id` (Telegram ID, миграция `003_user_id.sql`; в `documentation/DDL.sql` этой колонки нет). Список инструментов, операции, позиции и балансы каждого пользователя изолированы; тикер уникален в пределах портфеля пользователя. Справочник `operation_type` общий.
- Доступ ограничен whitelist `TELEGRAM_ALLOWED_USER_IDS` (можно указать несколько ID через запятую), бот отвечает только в личных чатах.
- Данные, созданные до миграции 003, получают `user_id = 0`; перенести владельцу: `UPDATE <таблица> SET user_id = <id> WHERE user_id = 0` для `instruments`, `operations`, `portfolio_positions`, `portfolio_cash_balances`.
- Цены и новости из открытых источников берутся из знаний/возможностей выбранной модели (например, у OpenRouter web-поиск через суффикс `:online`); отдельного tool для котировок пока нет.
