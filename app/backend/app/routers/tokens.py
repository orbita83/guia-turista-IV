"""Rotas de login por senha e de renovação do token de acesso."""

from http import HTTPStatus
from typing import Annotated

from fastapi import APIRouter, Form, HTTPException, Response

from app.dependencies import (
    ACCESS_TOKEN_COOKIE,
    UNAUTHORIZED_HEADERS,
    AuthServiceDep,
    CurrentAccount,
    SettingsDep,
)
from app.schemas.users import TokenResponse
from app.services.auth import (
    InvalidCredentialsError,
    IssuedToken,
    RefreshWindowExpiredError,
)

router = APIRouter(prefix='/api/v1/auth', tags=['autenticação'])

COOKIE_PATH = '/api/v1'


def _unauthorized(detail: str) -> HTTPException:
    return HTTPException(
        status_code=HTTPStatus.UNAUTHORIZED,
        detail=detail,
        headers=UNAUTHORIZED_HEADERS,
    )


def _publish(
    issued: IssuedToken, response: Response, settings: SettingsDep
) -> TokenResponse:
    """Grava o cookie HttpOnly e devolve o corpo do token."""
    response.set_cookie(
        key=ACCESS_TOKEN_COOKIE,
        value=issued.access_token,
        max_age=issued.expires_in,
        path=COOKIE_PATH,
        httponly=True,
        samesite='lax',
        secure=settings.session_cookie_secure,
    )
    return TokenResponse(
        access_token=issued.access_token, expires_in=issued.expires_in
    )


@router.post(
    '/token',
    response_model=TokenResponse,
    responses={
        HTTPStatus.UNAUTHORIZED: {'description': 'Credenciais inválidas'}
    },
)
async def login(
    username: Annotated[str, Form(min_length=1, max_length=254)],
    password: Annotated[str, Form(min_length=1, max_length=128)],
    response: Response,
    service: AuthServiceDep,
    settings: SettingsDep,
) -> TokenResponse:
    """Entra com e-mail (campo `username`) e senha, como no Authorize."""
    try:
        issued = await service.login(username, password)
    except InvalidCredentialsError as exc:
        raise _unauthorized('E-mail ou senha incorretos.') from exc
    return _publish(issued, response, settings)


@router.post(
    '/refresh_token',
    response_model=TokenResponse,
    responses={
        HTTPStatus.UNAUTHORIZED: {
            'description': 'Token inválido ou fora da janela de renovação'
        }
    },
)
async def refresh_token(
    account: CurrentAccount,
    response: Response,
    service: AuthServiceDep,
    settings: SettingsDep,
) -> TokenResponse:
    """Renova o token ainda válido, até 8 horas depois do login."""
    try:
        issued = service.refresh(account)
    except RefreshWindowExpiredError as exc:
        raise _unauthorized('Faça login novamente.') from exc
    return _publish(issued, response, settings)
