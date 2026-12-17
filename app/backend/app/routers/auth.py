"""Rotas de sessão, login com Google, modo visitante e encerramento."""

import logging
from http import HTTPStatus
from typing import Annotated, Any, Literal

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, Response

from app.core.operational import operational_snapshot
from app.dependencies import (
    UNAUTHORIZED_HEADERS,
    AuthServiceDep,
    CurrentAccount,
    HttpClientDep,
    OptionalCurrentAccount,
    OptionalStorageDep,
    SettingsDep,
)
from app.models import User as DomainUser
from app.models import UserKind
from app.routers.cookies import (
    clear_access_token_cookie,
    set_access_token_cookie,
)
from app.schemas.auth import (
    GoogleLoginRequest,
    OperationalTelemetry,
    SessionResponse,
    User,
    UserResponse,
)
from app.services.auth import (
    GoogleEmailConflictError,
    GoogleProfile,
    InvalidRestoreError,
    SessionGrant,
)
from app.services.integrations import verify_google_token
from app.services.sessions import (
    session_timing,
    storage_user_key,
    visitor_remaining_ms,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix='/api/v1/auth', tags=['autenticação'])


class AuthDeps:
    """Dependências compartilhadas pelas rotas de autenticação."""

    def __init__(
        self,
        service: AuthServiceDep,
        storage: OptionalStorageDep,
        settings: SettingsDep,
    ) -> None:
        self.service = service
        self.storage = storage
        self.settings = settings


type AuthDepsDep = Annotated[AuthDeps, Depends()]


def _schema_user_kind(
    kind: UserKind,
) -> Literal['local', 'google', 'visitante']:
    if kind is UserKind.local:
        return 'local'
    if kind is UserKind.google:
        return 'google'
    return 'visitante'


def _user_response(user: DomainUser) -> User:
    return User(
        id=str(user.id),
        nome=user.name or 'Viajante',
        email=user.email or '',
        foto=user.picture_url or '',
        tipo=_schema_user_kind(user.kind),
    )


def _forget_visitor_storage(storage: Any, visitor_id: int | None) -> None:
    if storage is None or visitor_id is None:
        return
    try:
        key = storage_user_key(visitor_id, UserKind.visitante)
        storage.forget_visitor(key)
    except (OSError, ValueError, RuntimeError) as exc:
        logger.warning(
            'Falha ao limpar viagens temporárias do visitante %s (%s).',
            visitor_id,
            type(exc).__name__,
        )


def _grant_response(
    grant: SessionGrant, response: Response, deps: AuthDeps
) -> UserResponse:
    _forget_visitor_storage(deps.storage, grant.removed_visitor_id)
    set_access_token_cookie(response, grant.token, deps.settings)
    started, duration_ms = session_timing(
        grant.account.claims.auth_time, now=grant.account.claims.auth_time
    )
    return UserResponse(
        usuario=_user_response(grant.account.user),
        session_started_at=started,
        session_duration_ms=duration_ms,
    )


@router.get('/session', response_model=SessionResponse)
async def get_session(
    request: Request,
    account: OptionalCurrentAccount,
    storage: OptionalStorageDep,
    settings: SettingsDep,
) -> SessionResponse:
    """Devolve o estado atual da sessão e os parâmetros iniciais da SPA."""
    started_at, duration_ms = (
        session_timing(account.claims.auth_time)
        if account is not None
        else (None, None)
    )
    operational = None
    if account is not None and storage is not None:
        try:
            operational = operational_snapshot(
                storage, request.app.state.started_at
            )
        except OSError, ValueError, TypeError, AttributeError:
            # Falha nas métricas não impede o bootstrap da sessão.
            logger.warning(
                'Telemetria operacional indisponível ao consultar sessão.'
            )
    remaining = (
        visitor_remaining_ms(account.user.expires_at)
        if account is not None and account.user.kind is UserKind.visitante
        else None
    )
    return SessionResponse(
        usuario=_user_response(account.user) if account is not None else None,
        google_client_id=settings.google_client_id,
        telemetria_operacional=(
            OperationalTelemetry.model_validate(operational)
            if operational is not None
            else None
        ),
        ufs=sorted(settings.states),
        session_started_at=started_at,
        session_duration_ms=duration_ms,
        visitor_remaining_ms=remaining,
    )


@router.post(
    '/google',
    response_model=UserResponse,
    responses={
        HTTPStatus.UNAUTHORIZED: {'description': 'Credencial Google inválida'},
        HTTPStatus.CONFLICT: {
            'description': 'E-mail já cadastrado em conta local'
        },
    },
)
async def login_google(
    payload: GoogleLoginRequest,
    response: Response,
    account: OptionalCurrentAccount,
    client: HttpClientDep,
    deps: AuthDepsDep,
) -> UserResponse:
    """Autentica via credencial Google e emite token JWT em cookie HttpOnly."""
    try:
        profile_data = await verify_google_token(
            client,
            payload.credential.strip(),
            google_client_id=deps.settings.google_client_id,
        )
    except (httpx.HTTPError, ValueError) as exc:
        logger.warning(
            'Falha na validação da credencial Google: %s', type(exc).__name__
        )
        profile_data = None
    if not isinstance(profile_data, dict):
        raise HTTPException(
            status_code=HTTPStatus.UNAUTHORIZED,
            detail='Credencial Google inválida.',
            headers=UNAUTHORIZED_HEADERS,
        )

    google_sub = str(
        profile_data.get('sub') or profile_data.get('id') or ''
    ).strip()
    if not google_sub:
        raise HTTPException(
            status_code=HTTPStatus.UNAUTHORIZED,
            detail='A credencial Google não contém uma identidade válida.',
            headers=UNAUTHORIZED_HEADERS,
        )

    profile = GoogleProfile(
        google_sub=google_sub,
        name=str(
            profile_data.get('name')
            or profile_data.get('nome')
            or 'Usuário Google'
        ),
        email=str(profile_data.get('email') or '').strip() or None,
        picture_url=(
            str(
                profile_data.get('picture') or profile_data.get('foto') or ''
            ).strip()
            or None
        ),
    )
    try:
        grant = await deps.service.login_google(profile, current=account)
    except GoogleEmailConflictError as exc:
        raise HTTPException(
            status_code=HTTPStatus.CONFLICT,
            detail='E-mail já cadastrado em conta local.',
        ) from exc

    return _grant_response(grant, response, deps)


@router.post('/visitor', response_model=UserResponse)
async def login_visitor(
    response: Response,
    account: OptionalCurrentAccount,
    deps: AuthDepsDep,
) -> UserResponse:
    """Cria conta visitante de 2h e emite token JWT em cookie HttpOnly."""
    grant = await deps.service.login_visitor(current=account)
    if deps.storage is not None:
        deps.storage.ensure_visitor(
            storage_user_key(grant.account.user.id, UserKind.visitante)
        )
    return _grant_response(grant, response, deps)


@router.post(
    '/restore-google',
    response_model=UserResponse,
    responses={
        HTTPStatus.UNAUTHORIZED: {
            'description': 'Sessão visitante inválida ou sem vínculo Google'
        }
    },
)
async def restore_google_user(
    response: Response,
    account: CurrentAccount,
    deps: AuthDepsDep,
) -> UserResponse:
    """Restaura a conta Google vinculada ao visitante e remove o visitante."""
    try:
        grant = await deps.service.restore_google(account)
    except InvalidRestoreError as exc:
        raise HTTPException(
            status_code=HTTPStatus.UNAUTHORIZED,
            detail='Não há uma sessão Google válida para restaurar.',
            headers=UNAUTHORIZED_HEADERS,
        ) from exc

    return _grant_response(grant, response, deps)


@router.post('/logout', status_code=HTTPStatus.NO_CONTENT)
async def logout(
    account: OptionalCurrentAccount,
    deps: AuthDepsDep,
) -> Response:
    """Apaga o cookie de acesso e remove a conta visitante do banco."""
    removed_visitor_id = await deps.service.logout(account)
    _forget_visitor_storage(deps.storage, removed_visitor_id)
    response = Response(status_code=HTTPStatus.NO_CONTENT)
    clear_access_token_cookie(response, deps.settings)
    return response
