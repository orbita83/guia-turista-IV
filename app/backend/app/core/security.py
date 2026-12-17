"""Hash de senha Argon2 e criação e leitura do JWT de acesso."""

from dataclasses import dataclass
from datetime import UTC, datetime

import jwt
from pwdlib import PasswordHash

_hasher = PasswordHash.recommended()

# Hash de uma senha descartável, usado quando o e-mail não existe: o login
# gasta o mesmo tempo nos dois casos (SE-06).
DUMMY_PASSWORD_HASH = _hasher.hash('senha-descartavel')

REQUIRED_CLAIMS = ['exp', 'sub', 'auth_time']


class InvalidAccessTokenError(Exception):
    """Token ausente de claim, adulterado, vencido ou malformado."""


@dataclass(frozen=True)
class TokenClaims:
    """Claims validadas de um token de acesso."""

    subject: str
    auth_time: datetime
    expires_at: datetime


def hash_password(password: str) -> str:
    """Gera o hash Argon2 da senha. Bloqueante: rode fora do event loop."""
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    """Confere a senha com o hash. Bloqueante: rode fora do event loop."""
    return _hasher.verify(password, password_hash)


def create_access_token(
    subject: str,
    *,
    auth_time: datetime,
    expires_at: datetime,
    secret_key: str,
    algorithm: str,
) -> str:
    """Assina um JWT com `sub`, `auth_time` e `exp`, sem dado pessoal."""
    return jwt.encode(
        {
            'sub': subject,
            'auth_time': int(auth_time.timestamp()),
            'exp': int(expires_at.timestamp()),
        },
        secret_key,
        algorithm=algorithm,
    )


def decode_access_token(
    token: str, *, secret_key: str, algorithm: str
) -> TokenClaims:
    """Valida assinatura, validade e claims do token de acesso."""
    try:
        payload = jwt.decode(
            token,
            secret_key,
            algorithms=[algorithm],
            options={'require': REQUIRED_CLAIMS},
        )
    except jwt.InvalidTokenError as exc:
        raise InvalidAccessTokenError from exc
    subject = payload['sub']
    auth_time = payload['auth_time']
    if (
        not subject
        or isinstance(auth_time, bool)
        or not isinstance(auth_time, int)
    ):
        raise InvalidAccessTokenError
    return TokenClaims(
        subject=subject,
        auth_time=datetime.fromtimestamp(auth_time, UTC),
        expires_at=datetime.fromtimestamp(payload['exp'], UTC),
    )
