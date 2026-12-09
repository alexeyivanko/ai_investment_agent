import logging
from contextlib import asynccontextmanager
from pathlib import Path
from typing import AsyncIterator

import asyncpg

from app.errors import AppError

logger = logging.getLogger(__name__)

MIGRATIONS_LOCK_ID = 727274


class Database:
    def __init__(self, pool: asyncpg.Pool):
        self.pool = pool

    @classmethod
    async def create(cls, dsn: str, min_size: int = 1, max_size: int = 5) -> "Database":
        pool = await asyncpg.create_pool(dsn, min_size=min_size, max_size=max_size)
        return cls(pool)

    async def close(self) -> None:
        await self.pool.close()

    @asynccontextmanager
    async def connection(self) -> AsyncIterator[asyncpg.Connection]:
        async with self.pool.acquire() as conn:
            yield conn

    @asynccontextmanager
    async def transaction(self) -> AsyncIterator[asyncpg.Connection]:
        """Одна транзакция БД. Любая ошибка откатывает все изменения.

        Ошибки ограничений БД переводятся в AppError 422.
        """
        async with self.pool.acquire() as conn:
            try:
                async with conn.transaction():
                    yield conn
            except asyncpg.CheckViolationError as exc:
                raise AppError(
                    422, f"Нарушено ограничение БД: {exc.constraint_name}"
                ) from exc
            except asyncpg.ForeignKeyViolationError as exc:
                raise AppError(
                    404, f"Связанная запись не найдена: {exc.constraint_name}"
                ) from exc


async def run_migrations(db: Database, migrations_dir: Path) -> list[str]:
    """Применяет по порядку *.sql из каталога, ещё не применённые к БД."""
    applied_now: list[str] = []
    async with db.connection() as conn:
        await conn.execute("SELECT pg_advisory_lock($1)", MIGRATIONS_LOCK_ID)
        try:
            await conn.execute(
                """
                CREATE TABLE IF NOT EXISTS schema_migrations (
                    version TEXT PRIMARY KEY,
                    applied_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                )
                """
            )
            rows = await conn.fetch("SELECT version FROM schema_migrations")
            applied = {row["version"] for row in rows}
            for path in sorted(migrations_dir.glob("*.sql")):
                if path.name in applied:
                    continue
                logger.info("Применяю миграцию %s", path.name)
                async with conn.transaction():
                    await conn.execute(path.read_text(encoding="utf-8"))
                    await conn.execute(
                        "INSERT INTO schema_migrations (version) VALUES ($1)",
                        path.name,
                    )
                applied_now.append(path.name)
        finally:
            await conn.execute("SELECT pg_advisory_unlock($1)", MIGRATIONS_LOCK_ID)
    return applied_now
