"""Composição das dependências das rotas e seus apelidos `Annotated`."""

import logging
import math
import time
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

logger = logging.getLogger(__name__)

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


def get_session_storage(request: Request) -> Any:
    user = request.session.get('usuario')
    if not isinstance(user, dict) or not user.get('id'):
        return None
    return get_storage(request)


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


def get_current_user(
    request: Request, storage: Annotated[Any, Depends(get_session_storage)]
) -> dict[str, Any]:
    user = request.session.get('usuario')
    if not isinstance(user, dict) or not user.get('id'):
        raise HTTPException(
            status_code=HTTPStatus.UNAUTHORIZED,
            detail='Autenticação necessária.',
        )

    session_id = request.session.get('session_id')
    if not isinstance(session_id, str) or not storage.valid_session(
        session_id, str(user['id']), str(user.get('tipo', ''))
    ):
        request.session.clear()
        raise HTTPException(
            status_code=HTTPStatus.UNAUTHORIZED,
            detail='Sessão inválida ou encerrada.',
        )

    if user.get('tipo') == 'visitante':
        expiration = request.session.get('visitor_expires_at')
        if isinstance(expiration, bool) or not isinstance(
            expiration, (int, float, str)
        ):
            expires_at: float = 0.0
        else:
            try:
                expires_at = float(expiration)
            except TypeError, ValueError, OverflowError:
                expires_at = 0
        if not math.isfinite(expires_at) or time.time() >= expires_at:
            storage.revoke_session(session_id)
            try:
                storage.forget_visitor(str(user['id']))
            except Exception as error:  # noqa: BLE001 - revogação deve prevalecer sobre falha de limpeza
                logger.warning(
                    'Falha ao limpar sessão visitante expirada: %s',
                    type(error).__name__,
                )
            request.session.clear()
            raise HTTPException(
                status_code=HTTPStatus.UNAUTHORIZED,
                detail='A sessão de visitante expirou.',
            )
    return user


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
type CurrentUser = Annotated[dict[str, Any], Depends(get_current_user)]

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
    users: UserRepositoryDep, settings: SettingsDep
) -> AuthService:
    return AuthService(users, settings)


type UserServiceDep = Annotated[UserService, Depends(get_user_service)]
type AuthServiceDep = Annotated[AuthService, Depends(get_auth_service)]


async def get_current_account(
    bearer: BearerTokenDep,
    cookie: CookieTokenDep,
    service: AuthServiceDep,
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
        return await service.authenticate(token)
    except InvalidAccessTokenError as exc:
        raise HTTPException(
            status_code=HTTPStatus.UNAUTHORIZED,
            detail='Token inválido ou expirado.',
            headers=UNAUTHORIZED_HEADERS,
        ) from exc


type CurrentAccount = Annotated[
    AuthenticatedAccount, Depends(get_current_account)
]
