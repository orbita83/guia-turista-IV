"""Login por e-mail e senha, emissão, renovação e leitura do token."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from anyio.to_thread import run_sync

from app.core.config import Settings
from app.core.security import (
    DUMMY_PASSWORD_HASH,
    InvalidAccessTokenError,
    TokenClaims,
    create_access_token,
    decode_access_token,
    verify_password,
)
from app.models import User, UserKind
from app.repositories.users import UserRepository
from app.schemas.users import MAX_USER_ID

REFRESH_WINDOW = timedelta(hours=8)


class InvalidCredentialsError(Exception):
    """E-mail inexistente ou senha errada; os dois casos são iguais."""


class RefreshWindowExpiredError(Exception):
    """Passaram 8 horas desde o login; é preciso entrar de novo."""


@dataclass(frozen=True)
class IssuedToken:
    """Token assinado e sua validade em segundos."""

    access_token: str
    expires_in: int


@dataclass(frozen=True)
class AuthenticatedAccount:
    """Conta confirmada no banco e as claims do token que a identificou."""

    user: User
    claims: TokenClaims


class AuthService:
    """Autenticação por senha e por token de acesso."""

    def __init__(self, users: UserRepository, settings: Settings) -> None:
        self._users = users
        self._settings = settings

    async def login(self, email: str, password: str) -> IssuedToken:
        """Confere e-mail e senha e emite um token novo."""
        user = await self._users.get_by_email(email.strip().lower())
        stored_hash = user.password_hash if user is not None else None
        valid = await run_sync(
            verify_password, password, stored_hash or DUMMY_PASSWORD_HASH
        )
        if (
            user is None
            or user.kind is not UserKind.local
            or stored_hash is None
            or not valid
        ):
            raise InvalidCredentialsError
        now = datetime.now(UTC)
        return self._issue(user, auth_time=now, now=now)

    async def authenticate(self, token: str) -> AuthenticatedAccount:
        """Valida o token e confirma no banco que a conta ainda vale."""
        claims = decode_access_token(
            token,
            secret_key=self._settings.secret_key,
            algorithm=self._settings.algorithm,
        )
        if not claims.subject.isascii() or not claims.subject.isdigit():
            raise InvalidAccessTokenError
        user_id = int(claims.subject)
        if not 0 < user_id <= MAX_USER_ID:
            raise InvalidAccessTokenError
        user = await self._users.get_by_id(user_id)
        if user is None or (
            user.expires_at is not None
            and user.expires_at <= datetime.now(UTC)
        ):
            raise InvalidAccessTokenError
        return AuthenticatedAccount(user=user, claims=claims)

    def refresh(self, account: AuthenticatedAccount) -> IssuedToken:
        """Emite novo token, preservando o `auth_time` do login."""
        now = datetime.now(UTC)
        if now - account.claims.auth_time >= REFRESH_WINDOW:
            raise RefreshWindowExpiredError
        return self._issue(
            account.user, auth_time=account.claims.auth_time, now=now
        )

    def _issue(
        self, user: User, *, auth_time: datetime, now: datetime
    ) -> IssuedToken:
        expires_at = now + timedelta(
            minutes=self._settings.access_token_expire_minutes
        )
        if user.expires_at is not None:
            expires_at = min(expires_at, user.expires_at)
        token = create_access_token(
            str(user.id),
            auth_time=auth_time,
            expires_at=expires_at,
            secret_key=self._settings.secret_key,
            algorithm=self._settings.algorithm,
        )
        return IssuedToken(
            access_token=token,
            expires_in=int((expires_at - now).total_seconds()),
        )
