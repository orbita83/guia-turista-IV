"""Testes do hash de senha e do JWT de acesso."""

from datetime import UTC, datetime, timedelta

import jwt
import pytest
from freezegun import freeze_time

from app.core.security import (
    InvalidAccessTokenError,
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)

SECRET = 'chave-de-teste-com-pelo-menos-32-bytes'
ALGORITHM = 'HS256'
START = datetime(2026, 1, 1, 12, 0, 0, tzinfo=UTC)


def _token(subject: str = '7', *, minutes: int = 30) -> str:
    return create_access_token(
        subject,
        auth_time=START,
        expires_at=START + timedelta(minutes=minutes),
        secret_key=SECRET,
        algorithm=ALGORITHM,
    )


def _decode(token: str):
    return decode_access_token(token, secret_key=SECRET, algorithm=ALGORITHM)


def test_hash_usa_argon2_e_nao_guarda_a_senha() -> None:
    password_hash = hash_password('senha-segura-123')

    assert password_hash.startswith('$argon2')
    assert 'senha-segura-123' not in password_hash
    assert verify_password('senha-segura-123', password_hash)
    assert not verify_password('outra-senha-123', password_hash)


def test_token_leva_so_sub_auth_time_e_exp() -> None:
    token = _token()

    with freeze_time(START):
        payload = jwt.decode(token, SECRET, algorithms=[ALGORITHM])

    assert payload == {
        'sub': '7',
        'auth_time': int(START.timestamp()),
        'exp': int((START + timedelta(minutes=30)).timestamp()),
    }


def test_decodifica_as_claims_do_token() -> None:
    with freeze_time(START):
        claims = _decode(_token())

    assert claims.subject == '7'
    assert claims.auth_time == START
    assert claims.expires_at == START + timedelta(minutes=30)


def test_token_vale_aos_29_59_e_expira_aos_30_00() -> None:
    token = _token()

    with freeze_time(START + timedelta(minutes=29, seconds=59)):
        assert _decode(token).subject == '7'
    with (
        freeze_time(START + timedelta(minutes=30)),
        pytest.raises(InvalidAccessTokenError),
    ):
        _decode(token)


def test_token_adulterado_e_recusado() -> None:
    header, payload, signature = _token().split('.')
    tampered = f'{header}.{payload}.{signature[:-2]}AA'

    with freeze_time(START), pytest.raises(InvalidAccessTokenError):
        _decode(tampered)


def test_token_assinado_com_outra_chave_e_recusado() -> None:
    forged = jwt.encode(
        {'sub': '7', 'auth_time': 1, 'exp': 4_000_000_000},
        'outra-chave-tambem-com-32-bytes-ou-mais',
        algorithm=ALGORITHM,
    )

    with pytest.raises(InvalidAccessTokenError):
        _decode(forged)


@pytest.mark.parametrize(
    'claims',
    [
        {'auth_time': 1, 'exp': 4_000_000_000},
        {'sub': '7', 'exp': 4_000_000_000},
        {'sub': '7', 'auth_time': 1},
        {'sub': '', 'auth_time': 1, 'exp': 4_000_000_000},
        {'sub': '7', 'auth_time': 'ontem', 'exp': 4_000_000_000},
    ],
)
def test_token_sem_claim_obrigatoria_e_recusado(claims: dict) -> None:
    token = jwt.encode(claims, SECRET, algorithm=ALGORITHM)

    with pytest.raises(InvalidAccessTokenError):
        _decode(token)


def test_token_sem_assinatura_e_recusado() -> None:
    unsigned = jwt.encode(
        {'sub': '7', 'auth_time': 1, 'exp': 4_000_000_000}, '', 'none'
    )

    with pytest.raises(InvalidAccessTokenError):
        _decode(unsigned)
