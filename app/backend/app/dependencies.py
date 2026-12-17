"""Composição das dependências das rotas e seus apelidos `Annotated`."""

from collections.abc import AsyncIterator
from http import HTTPStatus
from typing import Annotated, Any

import httpx
from fastapi import Depends, HTTPException, Request
from fastapi.security import APIKeyCookie, OAuth2PasswordBearer
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.circuit_breaker import CircuitBreaker
from app.core.config import Settings, get_settings
from app.core.security import InvalidAccessTokenError
from app.repositories.users import UserRepository
from app.services.auth import AuthenticatedAccount, AuthService
from app.services.users import UserService

ACCESS_TOKEN_COOKIE = 'guia_access_token'
UNAUTHORIZED_HEADERS = {'WWW-Authenticate': 'Bearer'}

# `auto_error=False`: a dependência escolhe entre os dois e responde o 401.
bearer_scheme = OAuth2PasswordBearer(
    tokenUrl='/api/v1/auth/token',
    refreshUrl='/api/v1/auth/refresh_token',
    auto_error=False,
)
cookie_scheme = APIKeyCookie(name=ACCESS_TOKEN_COOKIE, auto_error=False)


def get_http_client(request: Request) -> httpx.AsyncClient:
    client = getattr(request.app.state, 'http_client', None)
    if client is None:
        raise HTTPException(
            status_code=HTTPStatus.SERVICE_UNAVAILABLE,
            detail='Cliente HTTP indisponível.',
        )
    return client


def get_session_factory(
    request: Request,
) -> async_sessionmaker[AsyncSession] | None:
    """Obtém a fábrica de sessões do PostgreSQL armazenada no estado da API."""
    return getattr(request.app.state, 'session_factory', None)


def get_storage(request: Request) -> Any:
    storage = getattr(request.app.state, 'trip_storage', None)
    if storage is None:
        raise HTTPException(
            status_code=HTTPStatus.SERVICE_UNAVAILABLE,
            detail='Armazenamento indisponível.',
        )
    return storage


def get_optional_storage(request: Request) -> Any | None:
    """Storage para dados acessórios, como a telemetria do stream."""
    return getattr(request.app.state, 'trip_storage', None)


def get_circuit_breakers(request: Request) -> dict[str, CircuitBreaker]:
    breakers = getattr(request.app.state, 'circuit_breakers', None)
    if not isinstance(breakers, dict) or any(
        not isinstance(breakers.get(name), CircuitBreaker)
        for name in ('weather', 'guide')
    ):
        raise HTTPException(
            status_code=HTTPStatus.SERVICE_UNAVAILABLE,
            detail='Disjuntores de integração indisponíveis.',
        )
    return breakers


type HttpClientDep = Annotated[httpx.AsyncClient, Depends(get_http_client)]
type SettingsDep = Annotated[Settings, Depends(get_settings)]
type CircuitBreakersDep = Annotated[
    dict[str, CircuitBreaker], Depends(get_circuit_breakers)
]
type StorageDep = Annotated[Any, Depends(get_storage)]
type OptionalStorageDep = Annotated[Any | None, Depends(get_optional_storage)]
type SessionFactoryDep = Annotated[
    async_sessionmaker[AsyncSession] | None, Depends(get_session_factory)
]

type BearerTokenDep = Annotated[str | None, Depends(bearer_scheme)]
type CookieTokenDep = Annotated[str | None, Depends(cookie_scheme)]


async def get_db_session(
    factory: SessionFactoryDep,
) -> AsyncIterator[AsyncSession]:
    """Abre uma sessão do banco por requisição e a fecha ao final."""
    if factory is None:
        raise HTTPException(
            status_code=HTTPStatus.SERVICE_UNAVAILABLE,
            detail='Banco de dados indisponível.',
        )
    async with factory() as session:
        yield session


type DbSessionDep = Annotated[AsyncSession, Depends(get_db_session)]


def get_user_repository(session: DbSessionDep) -> UserRepository:
    return UserRepository(session)


type UserRepositoryDep = Annotated[
    UserRepository, Depends(get_user_repository)
]


def get_user_service(
    session: DbSessionDep, users: UserRepositoryDep
) -> UserService:
    return UserService(session, users)


def get_auth_service(
    session: DbSessionDep, users: UserRepositoryDep, settings: SettingsDep
) -> AuthService:
    return AuthService(session, users, settings)


type UserServiceDep = Annotated[UserService, Depends(get_user_service)]
type AuthServiceDep = Annotated[AuthService, Depends(get_auth_service)]


async def _authenticate_token(
    token: str,
    factory: SessionFactoryDep,
    settings: SettingsDep,
) -> AuthenticatedAccount:
    if factory is None:
        raise HTTPException(
            status_code=HTTPStatus.SERVICE_UNAVAILABLE,
            detail='Banco de dados indisponível.',
        )
    async with factory() as session:
        service = AuthService(session, UserRepository(session), settings)
        return await service.authenticate(token)


async def get_current_account(
    bearer: BearerTokenDep,
    cookie: CookieTokenDep,
    factory: SessionFactoryDep,
    settings: SettingsDep,
) -> AuthenticatedAccount:
    """Identifica a conta pelo token; o Bearer vale mais que o cookie."""
    token = bearer or cookie
    if not token:
        raise HTTPException(
            status_code=HTTPStatus.UNAUTHORIZED,
            detail='Autenticação necessária.',
            headers=UNAUTHORIZED_HEADERS,
        )
    try:
        return await _authenticate_token(token, factory, settings)
    except InvalidAccessTokenError as exc:
        raise HTTPException(
            status_code=HTTPStatus.UNAUTHORIZED,
            detail='Token inválido ou expirado.',
            headers=UNAUTHORIZED_HEADERS,
        ) from exc


async def get_optional_account(
    bearer: BearerTokenDep,
    cookie: CookieTokenDep,
    factory: SessionFactoryDep,
    settings: SettingsDep,
) -> AuthenticatedAccount | None:
    """Identifica a conta pelo token quando presente; senão, `None`."""
    token = bearer or cookie
    if not token:
        return None
    try:
        return await _authenticate_token(token, factory, settings)
    except InvalidAccessTokenError:
        return None


# Mantido durante a migração das rotas de viagem para preservar overrides.
get_current_user = get_current_account

type CurrentAccount = Annotated[
    AuthenticatedAccount, Depends(get_current_account)
]
type CurrentUser = Annotated[
    AuthenticatedAccount, Depends(get_current_account)
]
type OptionalCurrentAccount = Annotated[
    AuthenticatedAccount | None, Depends(get_optional_account)
]
