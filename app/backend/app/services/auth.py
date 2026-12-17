"""Login, emissão, renovação e leitura do token JWT para todas as contas."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from anyio.to_thread import run_sync
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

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
from app.services.sessions import VISITOR_TTL_SECONDS

REFRESH_WINDOW = timedelta(hours=8)
MAX_NAME_LENGTH = 120
MAX_EMAIL_LENGTH = 254
MAX_SUB_LENGTH = 255
MAX_PICTURE_LENGTH = 2048


class InvalidCredentialsError(Exception):
    """E-mail inexistente ou senha errada; os dois casos são iguais."""


class RefreshWindowExpiredError(Exception):
    """Passaram 8 horas desde o login ou a conta expirou."""


class GoogleEmailConflictError(Exception):
    """O e-mail da credencial Google já está vinculado a outra conta."""


class InvalidRestoreError(Exception):
    """Não há vínculo válido de restauração Google para este visitante."""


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


@dataclass(frozen=True)
class GoogleProfile:
    """Dados validados recebidos da credencial Google."""

    google_sub: str
    name: str
    email: str | None = None
    picture_url: str | None = None


@dataclass(frozen=True)
class SessionGrant:
    """Resultado de autenticação: conta, token e visitante removido."""

    account: AuthenticatedAccount
    token: IssuedToken
    removed_visitor_id: int | None = None


def _normalize_google_profile(
    profile: GoogleProfile,
) -> tuple[str, str, str | None, str | None]:
    clean_sub = profile.google_sub.strip()[:MAX_SUB_LENGTH]
    clean_name = (profile.name or '').strip()[:MAX_NAME_LENGTH] or (
        'Usuário Google'
    )
    clean_email = (profile.email or '').strip().lower()[:MAX_EMAIL_LENGTH]
    clean_picture = (profile.picture_url or '').strip()[:MAX_PICTURE_LENGTH]
    return (
        clean_sub,
        clean_name,
        clean_email or None,
        clean_picture or None,
    )


class AuthService:
    """Autenticação por senha, Google, visitante e token de acesso."""

    def __init__(
        self, session: AsyncSession, users: UserRepository, settings: Settings
    ) -> None:
        self._session = session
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
        # Encerra a transação de leitura antes de I/O externo ou SSE (DB-11).
        await self._session.commit()
        if user is None or (
            user.expires_at is not None
            and user.expires_at <= datetime.now(UTC)
        ):
            raise InvalidAccessTokenError
        return AuthenticatedAccount(user=user, claims=claims)

    def refresh(self, account: AuthenticatedAccount) -> IssuedToken:
        """Emite novo token, preservando o `auth_time` do login."""
        now = datetime.now(UTC)
        if (
            account.user.expires_at is not None
            and account.user.expires_at <= now
        ):
            raise RefreshWindowExpiredError
        if now - account.claims.auth_time >= REFRESH_WINDOW:
            raise RefreshWindowExpiredError
        return self._issue(
            account.user, auth_time=account.claims.auth_time, now=now
        )

    async def login_google(
        self,
        profile: GoogleProfile,
        current: AuthenticatedAccount | None = None,
    ) -> SessionGrant:
        """Localiza ou cria a conta Google, removendo visitante anterior."""
        sub, name, email, picture = _normalize_google_profile(profile)
        user = await self._users.get_by_google_sub(sub)
        if email is not None:
            existing = await self._users.get_by_email(email)
            if existing is not None and (
                user is None or existing.id != user.id
            ):
                raise GoogleEmailConflictError
        if user is None:
            user = User(
                name=name,
                kind=UserKind.google,
                email=email,
                google_sub=sub,
                picture_url=picture,
            )
            self._users.add(user)
        else:
            user.name = name
            user.picture_url = picture
            if email is not None:
                user.email = email

        removed_visitor_id = await self._remove_active_visitor(current)
        try:
            await self._session.commit()
        except IntegrityError as exc:
            await self._session.rollback()
            raise GoogleEmailConflictError from exc

        now = datetime.now(UTC)
        return self._build_grant(user, now=now, removed_id=removed_visitor_id)

    async def login_visitor(
        self, current: AuthenticatedAccount | None = None
    ) -> SessionGrant:
        """Cria visitante com 2h e preserva conta Google para retorno."""
        now = datetime.now(UTC)
        restores_user_id = self._resolve_restore_target(current)
        removed_visitor_id = await self._remove_active_visitor(current)
        if removed_visitor_id is not None:
            await self._session.flush()
        await self._users.delete_expired_visitors(now)

        visitor = User(
            name='Viajante Convidado',
            kind=UserKind.visitante,
            expires_at=now + timedelta(seconds=VISITOR_TTL_SECONDS),
            restores_user_id=restores_user_id,
        )
        self._users.add(visitor)
        await self._session.commit()
        return self._build_grant(
            visitor, now=now, removed_id=removed_visitor_id
        )

    async def restore_google(
        self, current: AuthenticatedAccount
    ) -> SessionGrant:
        """Restaura a conta Google vinculada e remove o visitante."""
        now = datetime.now(UTC)
        visitor = current.user
        if (
            visitor.kind is not UserKind.visitante
            or visitor.expires_at is None
            or visitor.expires_at <= now
            or visitor.restores_user_id is None
        ):
            raise InvalidRestoreError

        google_user = await self._users.get_by_id(visitor.restores_user_id)
        if google_user is None or google_user.kind is not UserKind.google:
            raise InvalidRestoreError

        removed_visitor_id = await self._remove_active_visitor(current)
        await self._session.commit()
        return self._build_grant(
            google_user, now=now, removed_id=removed_visitor_id
        )

    async def logout(self, current: AuthenticatedAccount | None) -> int | None:
        """Remove a conta visitante no encerramento de sessão."""
        removed_visitor_id = await self._remove_active_visitor(current)
        if removed_visitor_id is not None:
            await self._session.commit()
        return removed_visitor_id

    async def _remove_active_visitor(
        self, current: AuthenticatedAccount | None
    ) -> int | None:
        if current is None or current.user.kind is not UserKind.visitante:
            return None
        visitor_id = current.user.id
        visitor = await self._users.get_by_id(visitor_id)
        if visitor is not None and visitor.kind is UserKind.visitante:
            await self._users.remove(visitor)
            return visitor_id
        return None

    @staticmethod
    def _resolve_restore_target(
        current: AuthenticatedAccount | None,
    ) -> int | None:
        if current is None:
            return None
        if current.user.kind is UserKind.google:
            return current.user.id
        if current.user.kind is UserKind.visitante:
            return current.user.restores_user_id
        return None

    def _build_grant(
        self,
        user: User,
        *,
        now: datetime,
        removed_id: int | None = None,
    ) -> SessionGrant:
        issued, claims = self._issue_with_claims(user, auth_time=now, now=now)
        return SessionGrant(
            account=AuthenticatedAccount(user=user, claims=claims),
            token=issued,
            removed_visitor_id=removed_id,
        )

    def _issue(
        self, user: User, *, auth_time: datetime, now: datetime
    ) -> IssuedToken:
        issued, _ = self._issue_with_claims(user, auth_time=auth_time, now=now)
        return issued

    def _issue_with_claims(
        self, user: User, *, auth_time: datetime, now: datetime
    ) -> tuple[IssuedToken, TokenClaims]:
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
        issued = IssuedToken(
            access_token=token,
            expires_in=max(0, int((expires_at - now).total_seconds())),
        )
        issued_auth_time = datetime.fromtimestamp(
            int(auth_time.timestamp()), UTC
        )
        issued_expires_at = datetime.fromtimestamp(
            int(expires_at.timestamp()), UTC
        )
        claims = TokenClaims(
            subject=str(user.id),
            auth_time=issued_auth_time,
            expires_at=issued_expires_at,
        )
        return issued, claims
