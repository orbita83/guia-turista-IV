"""Fixtures e ganchos compartilhados da suíte."""

import asyncio
import os
import sys
from collections.abc import AsyncIterator, Awaitable, Callable, Iterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
import pytest_asyncio
from fastapi.testclient import TestClient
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
    TokenClaims,
    create_access_token,
    hash_password,
)
from app.dependencies import get_session_factory  # noqa: E402 - idem
from app.main import app  # noqa: E402 - idem
from app.models import Base, User, UserKind  # noqa: E402 - idem
from app.repositories.trip import TripRepository  # noqa: E402 - idem
from app.routers import auth as auth_router  # noqa: E402 - idem
from app.routers import trips as trips_router  # noqa: E402 - idem
from app.services import trips as trip_services  # noqa: E402 - idem
from app.services.auth import AuthenticatedAccount  # noqa: E402 - idem
from app.services.trip_service import TripService  # noqa: E402 - idem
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


@pytest.fixture
def client(
    db_session_factory: async_sessionmaker[AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[TestClient]:
    """`TestClient` com lifespan, banco do teste e OSM indisponível."""

    async def unavailable_osm(
        *args: Any, **kwargs: Any
    ) -> tuple[list[dict[str, Any]], str]:
        return [], 'indisponivel'

    monkeypatch.setattr(trip_services, 'buscar_atrativos_osm', unavailable_osm)
    trips_router._recent_requests.clear()
    trips_router._active_requests.clear()
    app.dependency_overrides[get_session_factory] = lambda: db_session_factory
    with TestClient(app) as test_client:
        yield test_client
    trips_router._recent_requests.clear()
    trips_router._active_requests.clear()
    app.dependency_overrides.clear()


@pytest.fixture
def fake_google(monkeypatch: pytest.MonkeyPatch) -> None:
    """Login Google aceita qualquer credencial e usa-a como `sub` e nome."""

    async def verify(
        _client: httpx.AsyncClient, credential: str, *, google_client_id: str
    ) -> dict[str, str]:
        return {'sub': credential, 'name': credential}

    monkeypatch.setattr(auth_router, 'verify_google_token', verify)


def authenticated_account(
    user_id: int = 1,
    name: str = 'Viajante',
    kind: UserKind = UserKind.visitante,
) -> AuthenticatedAccount:
    """Conta autenticada em memória, para substituir `get_current_account`."""
    now = datetime.now(UTC)
    user = User(
        name=name,
        kind=kind,
        expires_at=(
            now + timedelta(hours=2) if kind == UserKind.visitante else None
        ),
    )
    user.id = user_id
    return AuthenticatedAccount(
        user=user,
        claims=TokenClaims(
            subject=str(user_id),
            auth_time=now,
            expires_at=now + timedelta(minutes=30),
        ),
    )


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


def _run_with_trip_service[T](
    factory: async_sessionmaker[AsyncSession],
    action: Callable[[TripService], Awaitable[T]],
) -> T:
    async def run() -> T:
        async with factory() as session:
            return await action(TripService(session, TripRepository(session)))

    return asyncio.run(run())


def seed_trip(
    factory: async_sessionmaker[AsyncSession],
    user_id: int | str,
    trip: dict[str, Any],
) -> dict[str, Any]:
    """Grava a viagem pela sessão, para testes síncronos com `TestClient`."""
    return _run_with_trip_service(
        factory, lambda service: service.create_trip(int(user_id), trip)
    )


def stored_trips(
    factory: async_sessionmaker[AsyncSession], user_id: int | str
) -> list[dict[str, Any]]:
    """Lê do banco as viagens do usuário, para testes síncronos."""
    return _run_with_trip_service(
        factory, lambda service: service.list_trips(int(user_id))
    )


class OpenSessionCounter:
    """Fábrica de sessões que registra quantas estão abertas a cada momento.

    Prova que planejamento e SSE não seguram conexão do pool (DB-11).
    """

    def __init__(self, factory: async_sessionmaker[AsyncSession]) -> None:
        self._factory = factory
        self.open_sessions = 0

    @asynccontextmanager
    async def __call__(self) -> AsyncIterator[AsyncSession]:
        async with self._factory() as session:
            self.open_sessions += 1
            try:
                yield session
            finally:
                self.open_sessions -= 1


def stored_payloads(
    factory: async_sessionmaker[AsyncSession], user_id: int | str
) -> list[dict[str, Any]]:
    """Lê o JSON gravado das viagens, sem o enriquecimento da resposta."""

    async def run() -> list[dict[str, Any]]:
        async with factory() as session:
            trips = await TripRepository(session).list_for_user(int(user_id))
            return [trip.payload for trip in trips]

    return asyncio.run(run())
