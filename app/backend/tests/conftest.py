"""Fixtures e ganchos compartilhados da suíte."""

import asyncio
import os
import sys
from collections.abc import AsyncIterator, Callable, Iterator
from datetime import UTC, datetime, timedelta

import httpx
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

# Antes de importar `app.main`: a API exige SECRET_KEY e a suíte não lê .env.
os.environ.setdefault('SECRET_KEY', 'test-secret-key-with-at-least-32-bytes')

from app.core.config import get_settings  # noqa: E402 - SECRET_KEY antes
from app.core.database import create_session_factory  # noqa: E402 - idem
from app.core.security import (  # noqa: E402 - idem
    create_access_token,
    hash_password,
)
from app.dependencies import get_session_factory  # noqa: E402 - idem
from app.main import app  # noqa: E402 - idem
from app.models import Base, User  # noqa: E402 - idem
from tests.factories import UserFactory  # noqa: E402 - idem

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


TEST_PASSWORD = 'senha-segura-123'


@pytest_asyncio.fixture
async def api(
    db_session_factory: async_sessionmaker[AsyncSession],
) -> AsyncIterator[httpx.AsyncClient]:
    """Cliente HTTP da API ligado ao PostgreSQL do teste, sem lifespan."""
    app.dependency_overrides[get_session_factory] = lambda: db_session_factory
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(
        transport=transport, base_url='http://test'
    ) as client:
        yield client
    app.dependency_overrides.clear()


@pytest_asyncio.fixture
async def local_user(db_session: AsyncSession) -> User:
    """Conta local gravada pela sessão, com a senha `TEST_PASSWORD`."""
    user = UserFactory.build(password_hash=hash_password(TEST_PASSWORD))
    db_session.add(user)
    await db_session.commit()
    return user


@pytest_asyncio.fixture
async def other_user(db_session: AsyncSession) -> User:
    """Segunda conta local, para os testes de acesso à conta alheia."""
    user = UserFactory.build(password_hash=hash_password(TEST_PASSWORD))
    db_session.add(user)
    await db_session.commit()
    return user


def access_token_for(
    user_id: int,
    *,
    auth_time: datetime | None = None,
    expires_in: timedelta = timedelta(minutes=30),
) -> str:
    """Assina um token de acesso válido para a conta, com a chave do teste."""
    settings = get_settings()
    now = datetime.now(UTC)
    return create_access_token(
        str(user_id),
        auth_time=auth_time or now,
        expires_at=now + expires_in,
        secret_key=settings.secret_key,
        algorithm=settings.algorithm,
    )


def bearer(token: str) -> dict[str, str]:
    """Cabeçalho `Authorization` com o token."""
    return {'Authorization': f'Bearer {token}'}
