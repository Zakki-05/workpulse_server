from collections.abc import AsyncGenerator
from functools import lru_cache
from typing import Any

import anyio
from sqlalchemy import create_engine
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings


class _SyncSessionAsyncAdapter:
    """Adapts a sync SQLAlchemy Session (e.g. pure-Python pg8000) to the AsyncSession interface."""

    def __init__(self, sync_session: Session) -> None:
        self._sync = sync_session

    def add(self, instance: Any) -> None:
        self._sync.add(instance)

    async def flush(self) -> None:
        await anyio.to_thread.run_sync(self._sync.flush)

    async def commit(self) -> None:
        await anyio.to_thread.run_sync(self._sync.commit)

    async def rollback(self) -> None:
        await anyio.to_thread.run_sync(self._sync.rollback)

    async def refresh(self, instance: Any) -> None:
        await anyio.to_thread.run_sync(self._sync.refresh, instance)

    async def delete(self, instance: Any) -> None:
        await anyio.to_thread.run_sync(self._sync.delete, instance)

    async def execute(self, statement: Any, params: Any = None) -> Any:
        if params is not None:
            return await anyio.to_thread.run_sync(self._sync.execute, statement, params)
        return await anyio.to_thread.run_sync(self._sync.execute, statement)

    async def close(self) -> None:
        await anyio.to_thread.run_sync(self._sync.close)


def _is_sync_driver(url: str) -> bool:
    return "+pg8000" in url or "+psycopg2" in url


def _build_async_connect_args(url: str, disable_prepared: bool) -> dict[str, Any]:
    if "+asyncpg" in url and (disable_prepared or "-pooler" in url):
        return {"statement_cache_size": 0}
    return {}


@lru_cache
def get_engine() -> AsyncEngine:
    """Lazily create the async SQLAlchemy engine with horizontal-scaling-safe pool defaults."""
    settings = get_settings()
    return create_async_engine(
        settings.DATABASE_URL,
        echo=settings.DEBUG,
        pool_pre_ping=True,
        pool_size=settings.DB_POOL_SIZE,
        max_overflow=settings.DB_MAX_OVERFLOW,
        pool_timeout=settings.DB_POOL_TIMEOUT,
        pool_recycle=settings.DB_POOL_RECYCLE,
        connect_args=_build_async_connect_args(
            settings.DATABASE_URL, settings.DB_DISABLE_PREPARED_STATEMENTS
        ),
    )


@lru_cache
def get_session_factory() -> async_sessionmaker[AsyncSession]:
    """Lazily create the async session factory."""
    return async_sessionmaker(
        bind=get_engine(),
        class_=AsyncSession,
        expire_on_commit=False,
        autoflush=False,
    )


@lru_cache
def _get_sync_session_factory() -> sessionmaker[Session]:
    settings = get_settings()
    sync_engine = create_engine(
        settings.DATABASE_URL,
        echo=settings.DEBUG,
        pool_pre_ping=True,
        pool_size=settings.DB_POOL_SIZE,
        max_overflow=settings.DB_MAX_OVERFLOW,
        pool_timeout=settings.DB_POOL_TIMEOUT,
        pool_recycle=settings.DB_POOL_RECYCLE,
    )
    return sessionmaker(bind=sync_engine, expire_on_commit=False, autoflush=False)


async def get_db() -> AsyncGenerator[Any, None]:
    """Provide a database session per request (asyncpg or pure-Python pg8000 fallback)."""
    settings = get_settings()
    if _is_sync_driver(settings.DATABASE_URL):
        sync_factory = _get_sync_session_factory()
        sync_session = sync_factory()
        adapter = _SyncSessionAsyncAdapter(sync_session)
        try:
            yield adapter
        finally:
            await adapter.close()
        return

    session_factory = get_session_factory()
    async with session_factory() as session:
        try:
            yield session
        finally:
            await session.close()
