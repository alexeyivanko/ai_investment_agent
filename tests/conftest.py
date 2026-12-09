import os
from pathlib import Path
from urllib.parse import urlparse, urlunparse

import asyncpg
import pytest

from app.db import Database, run_migrations

TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL")
MIGRATIONS_DIR = Path(__file__).resolve().parents[1] / "migrations"


async def _ensure_database(url: str) -> None:
    parsed = urlparse(url)
    db_name = parsed.path.lstrip("/")
    admin_url = urlunparse(parsed._replace(path="/postgres"))
    conn = await asyncpg.connect(admin_url)
    try:
        exists = await conn.fetchval("SELECT 1 FROM pg_database WHERE datname = $1", db_name)
        if not exists:
            await conn.execute(f'CREATE DATABASE "{db_name}"')
    finally:
        await conn.close()


@pytest.fixture
async def db():
    """Чистая тестовая БД с применёнными миграциями."""
    if not TEST_DATABASE_URL:
        pytest.skip("TEST_DATABASE_URL не задан (запуск: docker compose --profile test run --rm test)")
    await _ensure_database(TEST_DATABASE_URL)
    database = await Database.create(TEST_DATABASE_URL)
    await run_migrations(database, MIGRATIONS_DIR)
    async with database.connection() as conn:
        await conn.execute(
            "TRUNCATE operations, portfolio_positions, portfolio_cash_balances, "
            "instruments, chat_messages RESTART IDENTITY CASCADE"
        )
    yield database
    await database.close()
