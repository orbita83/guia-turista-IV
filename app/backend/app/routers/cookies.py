"""Helpers HTTP para gravação e remoção do cookie de acesso JWT."""

from fastapi import Response

from app.core.config import Settings
from app.dependencies import ACCESS_TOKEN_COOKIE
from app.services.auth import IssuedToken

COOKIE_PATH = '/api/v1'


def set_access_token_cookie(
    response: Response, issued: IssuedToken, settings: Settings
) -> None:
    """Grava o token JWT no cookie HttpOnly compartilhado pela API."""
    response.set_cookie(
        key=ACCESS_TOKEN_COOKIE,
        value=issued.access_token,
        max_age=issued.expires_in,
        path=COOKIE_PATH,
        httponly=True,
        samesite='lax',
        secure=settings.session_cookie_secure,
    )


def clear_access_token_cookie(response: Response, settings: Settings) -> None:
    """Remove o cookie HttpOnly de autenticação."""
    response.delete_cookie(
        key=ACCESS_TOKEN_COOKIE,
        path=COOKIE_PATH,
        httponly=True,
        samesite='lax',
        secure=settings.session_cookie_secure,
    )
