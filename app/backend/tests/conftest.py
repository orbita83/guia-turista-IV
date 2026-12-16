"""Fixtures e ganchos compartilhados da suíte."""

import asyncio
import sys
from collections.abc import AsyncIterator, Callable, Iterator

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.pool import NullPool
from testcontainers.community.postgres import PostgresContainer

from app.core.database import create_session_factory
from app.models import Base

if sys.platform == 'win32':
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())


def pytest_asyncio_loop_factories(
    config: pytest.Config, item: pytest.Item
) -> dict[str, Callable[[], asyncio.AbstractEventLoop]]:
    """Define o event loop dos testes assíncronos."""
    # O psycopg assíncrono não funciona no ProactorEventLoop do Windows.
    if sys.platform == 'win32':
        return {'selector': asyncio.SelectorEventLoop}
    return {'default': asyncio.new_event_loop}


@pytest.fixture(scope='session')
def postgres_url() -> Iterator[str]:
    """Sobe um PostgreSQL 18 efêmero para a sessão de testes."""
    with PostgresContainer('postgres:18', driver='psycopg') as container:
        yield container.get_connection_url()


@pytest.fixture(scope='session')
def db_engine(postgres_url: str) -> AsyncEngine:
    """Cria engine assíncrona com NullPool para isolar event loops."""
    return create_async_engine(
        postgres_url,
        poolclass=NullPool,
        connect_args={'prepare_threshold': None},
    )


@pytest_asyncio.fixture
async def db_session_factory(
    db_engine: AsyncEngine,
) -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    """Recria as tabelas a cada teste e devolve a fábrica de sessões."""
    async with db_engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    try:
        yield create_session_factory(db_engine)
    finally:
        async with db_engine.begin() as conn:
            await conn.run_sync(Base.metadata.drop_all)


@pytest_asyncio.fixture
async def db_session(
    db_session_factory: async_sessionmaker[AsyncSession],
) -> AsyncIterator[AsyncSession]:
    """Abre uma sessão assíncrona isolada para o teste."""
    async with db_session_factory() as session:
        yield session
