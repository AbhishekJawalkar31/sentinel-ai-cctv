from __future__ import annotations

import logging
from typing import AsyncGenerator

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase

from backend.config import get_settings

logger = logging.getLogger("surveillance.database")


def normalize_database_url(url: str) -> str:
    cleaned_url = url.strip()
    if cleaned_url.startswith("postgres://"):
        cleaned_url = cleaned_url.replace("postgres://", "postgresql+asyncpg://", 1)
    elif cleaned_url.startswith("postgresql://") and not cleaned_url.startswith("postgresql+asyncpg://"):
        cleaned_url = cleaned_url.replace("postgresql://", "postgresql+asyncpg://", 1)
    elif cleaned_url.startswith("sqlite://") and not cleaned_url.startswith("sqlite+aiosqlite://"):
        cleaned_url = cleaned_url.replace("sqlite://", "sqlite+aiosqlite://", 1)
    return cleaned_url


class Base(DeclarativeBase):
    pass


settings = get_settings()
NORMALIZED_DB_URL = normalize_database_url(settings.DATABASE_URL)

engine_kwargs = {
    "echo": settings.DEBUG,
}

if NORMALIZED_DB_URL.startswith("sqlite"):
    engine_kwargs["connect_args"] = {"check_same_thread": False}
else:
    engine_kwargs["pool_size"] = 10
    engine_kwargs["max_overflow"] = 20
    engine_kwargs["pool_pre_ping"] = True

engine: AsyncEngine = create_async_engine(NORMALIZED_DB_URL, **engine_kwargs)

AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autoflush=False,
    autocommit=False,
)


async def init_db() -> None:
    import backend.models
    from backend.migrations import run_migrations

    async with engine.begin() as conn:
        logger.info("Initializing database schema...")
        await conn.run_sync(Base.metadata.create_all)
        await run_migrations(conn)
        logger.info("Database schema initialized successfully.")


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    async with AsyncSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()
