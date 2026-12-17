"""Testes de integração de Google, visitante, restore, logout e sessão JWT."""

from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import jwt
import pytest
from freezegun import freeze_time
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.dependencies import ACCESS_TOKEN_COOKIE, get_http_client
from app.main import app
from app.models import User, UserKind
from tests.conftest import TEST_PASSWORD, access_token_for, bearer
from tests.factories import UserFactory

GOOGLE_URL = '/api/v1/auth/google'
VISITOR_URL = '/api/v1/auth/visitor'
RESTORE_URL = '/api/v1/auth/restore-google'
LOGOUT_URL = '/api/v1/auth/logout'
SESSION_URL = '/api/v1/auth/session'
FIVE_MINUTES_SECONDS = 300
THREE_SECONDS_MS = 3000.0
VISITOR_TTL_SECONDS = 7200
START = datetime(2026, 12, 16, 12, 0, 0, tzinfo=UTC)


def _claims(token: str) -> dict[str, int | str]:
    return jwt.decode(
        token,
        get_settings().secret_key,
        algorithms=['HS256'],
        options={'verify_exp': False},
    )


def _override_google_http(*payloads: dict[str, Any]) -> None:
    """Substitui o cliente HTTP para devolver payloads reais do tokeninfo."""
    responses = list(payloads)
    index = 0

    async def fake_client() -> AsyncIterator[httpx.AsyncClient]:
        def handler(request: httpx.Request) -> httpx.Response:
            nonlocal index
            assert str(request.url).startswith(
                'https://oauth2.googleapis.com/tokeninfo'
            )
            body = responses[min(index, len(responses) - 1)]
            index += 1
            return httpx.Response(200, json=body)

        async with httpx.AsyncClient(
            transport=httpx.MockTransport(handler)
        ) as client:
            yield client

    app.dependency_overrides[get_http_client] = fake_client


def _google_payload(**overrides: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        'sub': 'google-sub-1',
        'aud': get_settings().google_client_id,
        'iss': 'https://accounts.google.com',
        'email_verified': True,
        'email': 'ana@example.test',
        'name': 'Ana',
        'picture': 'https://example.test/1.png',
    }
    payload.update(overrides)
    return payload


async def _count_users(
    session: AsyncSession, kind: UserKind | None = None
) -> int:
    stmt = select(func.count()).select_from(User)
    if kind is not None:
        stmt = stmt.where(User.kind == kind)
    return await session.scalar(stmt) or 0


@pytest.mark.asyncio
async def test_google_login_grava_atualiza_e_sobrevive_a_novo_cliente(
    api: httpx.AsyncClient, db_session: AsyncSession
) -> None:
    _override_google_http(
        _google_payload(email='Ana@Example.test'),
        _google_payload(
            name='Ana Silva', picture='https://example.test/2.png'
        ),
    )

    first = await api.post(GOOGLE_URL, json={'credential': 'tok-1'})

    assert first.status_code == httpx.codes.OK
    user_body = first.json()['usuario']
    assert user_body['tipo'] == 'google'
    assert user_body['email'] == 'ana@example.test'
    set_cookie = first.headers['set-cookie']
    assert f'{ACCESS_TOKEN_COOKIE}=' in set_cookie
    assert 'HttpOnly' in set_cookie
    assert 'SameSite=lax' in set_cookie
    assert 'Path=/api/v1' in set_cookie

    token = api.cookies.get(ACCESS_TOKEN_COOKIE)
    assert token is not None
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url='http://test'
    ) as fresh_client:
        me_bearer = await fresh_client.get(
            '/api/v1/usuarios/me', headers=bearer(token)
        )
        fresh_client.cookies.set(ACCESS_TOKEN_COOKIE, token)
        me_cookie = await fresh_client.get('/api/v1/usuarios/me')

    assert me_bearer.status_code == httpx.codes.OK
    assert me_bearer.json()['id'] == user_body['id']
    assert me_cookie.status_code == httpx.codes.OK

    second = await api.post(GOOGLE_URL, json={'credential': 'tok-2'})

    assert second.status_code == httpx.codes.OK
    assert second.json()['usuario']['id'] == user_body['id']
    assert second.json()['usuario']['nome'] == 'Ana Silva'
    assert second.json()['usuario']['foto'] == 'https://example.test/2.png'
    assert await _count_users(db_session, UserKind.google) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize(
    'invalid_fields',
    [
        {'iss': 'https://evil.example.com'},
        {'email_verified': False},
    ],
)
async def test_google_login_rejeita_emissor_invalido_ou_email_nao_verificado(
    api: httpx.AsyncClient,
    db_session: AsyncSession,
    invalid_fields: dict[str, Any],
) -> None:
    _override_google_http(_google_payload(**invalid_fields))

    response = await api.post(GOOGLE_URL, json={'credential': 'bad-token'})

    assert response.status_code == httpx.codes.UNAUTHORIZED
    assert response.headers['www-authenticate'] == 'Bearer'
    assert await _count_users(db_session) == 0


@pytest.mark.asyncio
async def test_google_login_com_email_local_retorna_409_sem_perder_visitante(
    api: httpx.AsyncClient, db_session: AsyncSession, local_user: User
) -> None:
    local_id = local_user.id
    visitor_res = await api.post(VISITOR_URL)
    assert visitor_res.status_code == httpx.codes.OK
    visitor_id = int(visitor_res.json()['usuario']['id'])

    _override_google_http(
        _google_payload(
            sub='google-conflict-sub',
            email=(local_user.email or '').upper(),
        )
    )
    conflict = await api.post(GOOGLE_URL, json={'credential': 'google-cred'})

    assert conflict.status_code == httpx.codes.CONFLICT
    assert conflict.json() == {
        'detail': 'E-mail já cadastrado em conta local.'
    }
    still_visitor = await api.get('/api/v1/usuarios/me')
    assert still_visitor.status_code == httpx.codes.OK
    assert still_visitor.json()['id'] == str(visitor_id)
    db_session.expire_all()
    db_local = await db_session.get(User, local_id)
    assert db_local is not None
    assert db_local.kind is UserKind.local
    assert await db_session.get(User, visitor_id) is not None


@pytest.mark.asyncio
async def test_visitante_cria_2h_limpa_vencidos_e_limita_exp_do_jwt(
    api: httpx.AsyncClient, db_session: AsyncSession, local_user: User
) -> None:
    local_id = local_user.id
    expired_old = UserFactory.build(
        visitante=True, expires_at=START - timedelta(minutes=1)
    )
    other_active = UserFactory.build(
        visitante=True, expires_at=START + timedelta(minutes=30)
    )
    db_session.add_all([expired_old, other_active])
    await db_session.commit()
    expired_id = expired_old.id
    active_id = other_active.id

    with freeze_time(START):
        response = await api.post(VISITOR_URL)
        assert response.status_code == httpx.codes.OK
        visitor_id = int(response.json()['usuario']['id'])
        token = api.cookies.get(ACCESS_TOKEN_COOKIE)
        assert token is not None
        assert _claims(token)['exp'] == int(
            (START + timedelta(minutes=30)).timestamp()
        )

        near_expiry = UserFactory.build(
            visitante=True, expires_at=START + timedelta(minutes=5)
        )
        db_session.add(near_expiry)
        await db_session.commit()
        refreshed = await api.post(
            '/api/v1/auth/refresh_token',
            headers=bearer(access_token_for(near_expiry.id)),
        )
        assert refreshed.status_code == httpx.codes.OK
        assert refreshed.json()['expires_in'] == FIVE_MINUTES_SECONDS
        assert _claims(refreshed.json()['access_token'])['exp'] == int(
            (START + timedelta(minutes=5)).timestamp()
        )

    db_session.expire_all()
    created = await db_session.get(User, visitor_id)
    assert created is not None
    assert created.expires_at == START + timedelta(hours=2)
    assert created.restores_user_id is None
    assert await db_session.get(User, expired_id) is None
    assert await db_session.get(User, active_id) is not None
    assert await db_session.get(User, local_id) is not None


@pytest.mark.asyncio
async def test_visitante_vencido_recebe_401_em_rotas_refresh_e_restore(
    api: httpx.AsyncClient, db_session: AsyncSession
) -> None:
    _override_google_http(_google_payload())

    with freeze_time(START) as clock:
        google_res = await api.post(GOOGLE_URL, json={'credential': 'tok'})
        assert google_res.status_code == httpx.codes.OK
        google_id = int(google_res.json()['usuario']['id'])

        visitor_res = await api.post(VISITOR_URL)
        assert visitor_res.status_code == httpx.codes.OK
        visitor_id = int(visitor_res.json()['usuario']['id'])
        db_visitor = await db_session.get(User, visitor_id)
        assert db_visitor is not None
        assert db_visitor.restores_user_id == google_id

        clock.tick(timedelta(hours=2, seconds=1))
        me = await api.get('/api/v1/usuarios/me')
        refresh = await api.post('/api/v1/auth/refresh_token')
        restore = await api.post(RESTORE_URL)
        session = await api.get(SESSION_URL)

    for res in (me, refresh, restore):
        assert res.status_code == httpx.codes.UNAUTHORIZED
        assert res.headers['www-authenticate'] == 'Bearer'
    assert session.status_code == httpx.codes.OK
    assert session.json()['usuario'] is None


@pytest.mark.asyncio
async def test_restore_google_restaura_e_recusa_chamadas_sem_vinculo(
    api: httpx.AsyncClient, db_session: AsyncSession, local_user: User
) -> None:
    _override_google_http(_google_payload())

    unauth = await api.post(RESTORE_URL)
    assert unauth.status_code == httpx.codes.UNAUTHORIZED
    assert unauth.headers['www-authenticate'] == 'Bearer'

    standalone_visitor = await api.post(VISITOR_URL)
    assert standalone_visitor.status_code == httpx.codes.OK
    no_google = await api.post(RESTORE_URL)
    assert no_google.status_code == httpx.codes.UNAUTHORIZED

    local_token = access_token_for(local_user.id)
    assert (
        await api.post(RESTORE_URL, headers=bearer(local_token))
    ).status_code == httpx.codes.UNAUTHORIZED

    api.cookies.clear()
    google_res = await api.post(GOOGLE_URL, json={'credential': 'tok'})
    google_id = google_res.json()['usuario']['id']
    already_google = await api.post(RESTORE_URL)
    assert already_google.status_code == httpx.codes.UNAUTHORIZED

    first_visitor = await api.post(VISITOR_URL)
    first_visitor_id = int(first_visitor.json()['usuario']['id'])
    second_visitor = await api.post(VISITOR_URL)
    second_visitor_id = int(second_visitor.json()['usuario']['id'])
    old_visitor_token = api.cookies.get(ACCESS_TOKEN_COOKIE)
    assert old_visitor_token is not None

    restored = await api.post(RESTORE_URL)
    assert restored.status_code == httpx.codes.OK
    assert restored.json()['usuario']['id'] == google_id
    assert (await api.get(SESSION_URL)).json()['usuario']['id'] == google_id

    db_session.expire_all()
    assert await db_session.get(User, first_visitor_id) is None
    assert await db_session.get(User, second_visitor_id) is None
    replay = await api.post(RESTORE_URL, headers=bearer(old_visitor_token))
    assert replay.status_code == httpx.codes.UNAUTHORIZED
    assert replay.headers['www-authenticate'] == 'Bearer'


@pytest.mark.asyncio
async def test_logout_apaga_cookie_remove_visitante_e_preserva_demais(
    api: httpx.AsyncClient, db_session: AsyncSession, local_user: User
) -> None:
    _override_google_http(_google_payload())

    await api.post(VISITOR_URL)
    visitor_token = api.cookies.get(ACCESS_TOKEN_COOKIE)
    assert visitor_token is not None
    visitor_id = int(_claims(visitor_token)['sub'])

    logout_visitor = await api.post(LOGOUT_URL)
    assert logout_visitor.status_code == httpx.codes.NO_CONTENT
    set_cookie = logout_visitor.headers['set-cookie']
    assert f'{ACCESS_TOKEN_COOKIE}=' in set_cookie
    assert 'Max-Age=0' in set_cookie
    assert (
        await api.get('/api/v1/usuarios/me', headers=bearer(visitor_token))
    ).status_code == httpx.codes.UNAUTHORIZED
    assert await db_session.get(User, visitor_id) is None

    await api.post(
        '/api/v1/auth/token',
        data={'username': local_user.email or '', 'password': TEST_PASSWORD},
    )
    assert (await api.post(LOGOUT_URL)).status_code == httpx.codes.NO_CONTENT
    assert await db_session.get(User, local_user.id) is not None

    google_res = await api.post(GOOGLE_URL, json={'credential': 'tok'})
    google_id = int(google_res.json()['usuario']['id'])
    assert (await api.post(LOGOUT_URL)).status_code == httpx.codes.NO_CONTENT
    assert await db_session.get(User, google_id) is not None


@pytest.mark.asyncio
async def test_auth_session_expoe_timing_e_restante_por_tipo(
    api: httpx.AsyncClient, local_user: User
) -> None:
    _override_google_http(_google_payload())

    with freeze_time(START) as clock:
        await api.post(
            '/api/v1/auth/token',
            data={
                'username': local_user.email or '',
                'password': TEST_PASSWORD,
            },
        )
        clock.tick(timedelta(seconds=3))
        local_session = (await api.get(SESSION_URL)).json()

    assert local_session['usuario']['tipo'] == 'local'
    assert local_session['session_started_at'] == START.isoformat()
    assert local_session['session_duration_ms'] == THREE_SECONDS_MS
    assert local_session['visitor_remaining_ms'] is None

    with freeze_time(START) as clock:
        await api.post(GOOGLE_URL, json={'credential': 'tok'})
        clock.tick(timedelta(seconds=3))
        google_session = (await api.get(SESSION_URL)).json()

    assert google_session['usuario']['tipo'] == 'google'
    assert google_session['session_started_at'] == START.isoformat()
    assert google_session['session_duration_ms'] == THREE_SECONDS_MS
    assert google_session['visitor_remaining_ms'] is None

    with freeze_time(START) as clock:
        await api.post(VISITOR_URL)
        clock.tick(timedelta(seconds=3))
        visitor_session = (await api.get(SESSION_URL)).json()

    assert visitor_session['usuario']['tipo'] == 'visitante'
    assert visitor_session['session_started_at'] == START.isoformat()
    assert visitor_session['session_duration_ms'] == THREE_SECONDS_MS
    assert (
        visitor_session['visitor_remaining_ms']
        == (VISITOR_TTL_SECONDS - 3) * 1000
    )


@pytest.mark.asyncio
async def test_put_usuario_retorna_403_para_conta_google_e_visitante(
    api: httpx.AsyncClient, db_session: AsyncSession
) -> None:
    _override_google_http(_google_payload())
    update_payload = {
        'nome': 'Nome Alterado',
        'email': 'alterado@example.com',
        'senha': 'nova-senha-valida',
    }

    google_user = (
        await api.post(GOOGLE_URL, json={'credential': 'tok'})
    ).json()['usuario']
    google_id = int(google_user['id'])
    put_google = await api.put(
        f'/api/v1/usuarios/{google_id}', json=update_payload
    )
    assert put_google.status_code == httpx.codes.FORBIDDEN
    db_session.expire_all()
    db_google = await db_session.get(User, google_id)
    assert db_google is not None
    assert db_google.name == 'Ana'

    visitor = (await api.post(VISITOR_URL)).json()['usuario']
    visitor_id = int(visitor['id'])
    put_visitor = await api.put(
        f'/api/v1/usuarios/{visitor_id}', json=update_payload
    )
    assert put_visitor.status_code == httpx.codes.FORBIDDEN
    db_session.expire_all()
    db_visitor = await db_session.get(User, visitor_id)
    assert db_visitor is not None
    assert db_visitor.kind is UserKind.visitante
