"""Testes do login por senha e da renovação do token."""

from datetime import UTC, datetime, timedelta

import httpx
import jwt
import pytest
from freezegun import freeze_time
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.security import create_access_token
from app.models import User
from tests.conftest import TEST_PASSWORD, access_token_for, bearer
from tests.factories import UserFactory

TOKEN_URL = '/api/v1/auth/token'
REFRESH_URL = '/api/v1/auth/refresh_token'
TOKEN_LIFETIME_SECONDS = 1800
MAX_VISITOR_REFRESH_SECONDS = 600


def _form(user: User, password: str = TEST_PASSWORD) -> dict[str, str]:
    return {'username': user.email or '', 'password': password}


def _claims(token: str) -> dict[str, int | str]:
    return jwt.decode(
        token,
        get_settings().secret_key,
        algorithms=['HS256'],
        options={'verify_exp': False},
    )


@pytest.mark.asyncio
async def test_login_retorna_token_e_grava_o_cookie(
    api: httpx.AsyncClient, local_user: User
) -> None:
    response = await api.post(TOKEN_URL, data=_form(local_user))

    assert response.status_code == httpx.codes.OK
    body = response.json()
    assert body == {
        'access_token': body['access_token'],
        'token_type': 'bearer',
        'expires_in': TOKEN_LIFETIME_SECONDS,
    }
    assert _claims(body['access_token'])['sub'] == str(local_user.id)
    cookie = response.headers['set-cookie']
    assert f'guia_access_token={body["access_token"]}' in cookie
    assert 'HttpOnly' in cookie
    assert 'SameSite=lax' in cookie
    assert 'Path=/api/v1' in cookie


@pytest.mark.asyncio
async def test_login_pelo_formulario_do_authorize_do_docs(
    api: httpx.AsyncClient, local_user: User
) -> None:
    response = await api.post(
        TOKEN_URL,
        data={
            **_form(local_user),
            'grant_type': 'password',
            'scope': '',
            'client_id': '',
            'client_secret': '',
        },
    )

    assert response.status_code == httpx.codes.OK


@pytest.mark.asyncio
async def test_token_do_login_abre_a_rota_protegida_por_bearer_e_cookie(
    api: httpx.AsyncClient, local_user: User
) -> None:
    login = await api.post(TOKEN_URL, data=_form(local_user))
    token = login.json()['access_token']

    by_cookie = await api.get('/api/v1/usuarios/me')
    api.cookies.clear()
    by_bearer = await api.get('/api/v1/usuarios/me', headers=bearer(token))

    assert by_cookie.status_code == httpx.codes.OK
    assert by_bearer.status_code == httpx.codes.OK


@pytest.mark.asyncio
async def test_login_com_email_ou_senha_errados_da_a_mesma_resposta(
    api: httpx.AsyncClient, local_user: User
) -> None:
    wrong_password = await api.post(
        TOKEN_URL, data=_form(local_user, 'senha-errada-123')
    )
    unknown_email = await api.post(
        TOKEN_URL,
        data={'username': 'ninguem@example.com', 'password': TEST_PASSWORD},
    )

    assert wrong_password.status_code == httpx.codes.UNAUTHORIZED
    assert unknown_email.status_code == httpx.codes.UNAUTHORIZED
    assert wrong_password.json() == unknown_email.json()
    assert wrong_password.headers['www-authenticate'] == 'Bearer'
    assert unknown_email.headers['www-authenticate'] == 'Bearer'
    assert 'set-cookie' not in wrong_password.headers


@pytest.mark.asyncio
async def test_login_ignora_diferenca_de_maiusculas_no_email(
    api: httpx.AsyncClient, local_user: User
) -> None:
    response = await api.post(
        TOKEN_URL,
        data={
            'username': (local_user.email or '').upper(),
            'password': TEST_PASSWORD,
        },
    )

    assert response.status_code == httpx.codes.OK


@pytest.mark.asyncio
@pytest.mark.parametrize(
    'data',
    [
        {},
        {'username': 'a@example.com'},
        {'password': TEST_PASSWORD},
        {'username': 'a@example.com', 'password': 'x' * 129},
    ],
)
async def test_login_invalido_retorna_422(
    api: httpx.AsyncClient, data: dict[str, str]
) -> None:
    response = await api.post(TOKEN_URL, data=data)

    assert response.status_code == httpx.codes.UNPROCESSABLE_ENTITY


@pytest.mark.asyncio
async def test_renovacao_preserva_auth_time_e_grava_o_cookie(
    api: httpx.AsyncClient, local_user: User
) -> None:
    login_time = datetime.now(UTC) - timedelta(hours=1)
    token = access_token_for(local_user.id, auth_time=login_time)

    response = await api.post(REFRESH_URL, headers=bearer(token))

    assert response.status_code == httpx.codes.OK
    body = response.json()
    assert body['expires_in'] == TOKEN_LIFETIME_SECONDS
    assert _claims(body['access_token'])['auth_time'] == int(
        login_time.timestamp()
    )
    assert 'guia_access_token=' in response.headers['set-cookie']


@pytest.mark.asyncio
async def test_renovacao_aceita_ate_8_horas_e_recusa_depois(
    api: httpx.AsyncClient, local_user: User
) -> None:
    now = datetime.now(UTC)
    inside = access_token_for(
        local_user.id, auth_time=now - timedelta(hours=7, minutes=59)
    )
    outside = access_token_for(
        local_user.id, auth_time=now - timedelta(hours=8, seconds=1)
    )

    accepted = await api.post(REFRESH_URL, headers=bearer(inside))
    refused = await api.post(REFRESH_URL, headers=bearer(outside))

    assert accepted.status_code == httpx.codes.OK
    assert refused.status_code == httpx.codes.UNAUTHORIZED
    assert refused.headers['www-authenticate'] == 'Bearer'


@pytest.mark.asyncio
async def test_renovacao_sem_token_ou_com_token_vencido_retorna_401(
    api: httpx.AsyncClient, local_user: User
) -> None:
    expired = access_token_for(local_user.id, expires_in=timedelta(seconds=-1))

    without = await api.post(REFRESH_URL)
    with_expired = await api.post(REFRESH_URL, headers=bearer(expired))

    for response in (without, with_expired):
        assert response.status_code == httpx.codes.UNAUTHORIZED
        assert response.headers['www-authenticate'] == 'Bearer'


@pytest.mark.asyncio
async def test_token_do_login_vale_aos_29_59_e_expira_aos_30_00(
    api: httpx.AsyncClient, local_user: User
) -> None:
    start = datetime(2026, 6, 1, 12, 0, 0, tzinfo=UTC)
    with freeze_time(start) as clock:
        login = await api.post(TOKEN_URL, data=_form(local_user))
        headers = bearer(login.json()['access_token'])
        api.cookies.clear()

        clock.move_to(start + timedelta(minutes=29, seconds=59))
        before = await api.get('/api/v1/usuarios/me', headers=headers)
        clock.move_to(start + timedelta(minutes=30))
        after = await api.get('/api/v1/usuarios/me', headers=headers)

    assert before.status_code == httpx.codes.OK
    assert after.status_code == httpx.codes.UNAUTHORIZED


@pytest.mark.asyncio
@pytest.mark.parametrize('subject', ['abc', '-3', '0', '99999999999', '١٢'])
async def test_token_com_sub_que_nao_e_id_valido_retorna_401(
    api: httpx.AsyncClient, subject: str
) -> None:
    settings = get_settings()
    now = datetime.now(UTC)
    token = create_access_token(
        subject,
        auth_time=now,
        expires_at=now + timedelta(minutes=5),
        secret_key=settings.secret_key,
        algorithm=settings.algorithm,
    )

    response = await api.get('/api/v1/usuarios/me', headers=bearer(token))

    assert response.status_code == httpx.codes.UNAUTHORIZED
    assert response.headers['www-authenticate'] == 'Bearer'


@pytest.mark.asyncio
async def test_token_de_conta_com_validade_vencida_retorna_401(
    api: httpx.AsyncClient, db_session: AsyncSession
) -> None:
    visitor = UserFactory.build(
        visitante=True, expires_at=datetime.now(UTC) - timedelta(minutes=1)
    )
    db_session.add(visitor)
    await db_session.commit()

    response = await api.get(
        '/api/v1/usuarios/me',
        headers=bearer(access_token_for(visitor.id)),
    )

    assert response.status_code == httpx.codes.UNAUTHORIZED


@pytest.mark.asyncio
async def test_renovacao_nunca_passa_da_validade_da_conta(
    api: httpx.AsyncClient, db_session: AsyncSession
) -> None:
    visitor = UserFactory.build(
        visitante=True, expires_at=datetime.now(UTC) + timedelta(minutes=10)
    )
    db_session.add(visitor)
    await db_session.commit()

    response = await api.post(
        REFRESH_URL, headers=bearer(access_token_for(visitor.id))
    )

    assert response.status_code == httpx.codes.OK
    assert response.json()['expires_in'] <= MAX_VISITOR_REFRESH_SECONDS
