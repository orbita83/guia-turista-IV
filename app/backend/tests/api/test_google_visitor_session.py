"""Sessão do visitante e do Google: criação, restauração e cookies."""

from __future__ import annotations

from datetime import timedelta
from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from freezegun import freeze_time
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.dependencies import (
    ACCESS_TOKEN_COOKIE,
)
from app.models import User
from tests.conftest import (
    seed_trip,
    stored_trips,
)


def test_session_bootstrap_preserves_existing_frontend_contract(
    client: TestClient,
) -> None:
    response = client.get('/api/v1/auth/session')

    assert response.status_code == 200
    data = response.json()
    assert data['usuario'] is None
    assert data['google_client_id']
    assert data['ufs'] == sorted(data['ufs'])
    assert len(data['ufs']) == 27


def test_visitor_session_create_list_delete_and_logout(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    db_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    import app.routers.trips as trips_router

    login = client.post('/api/v1/auth/visitor')
    assert login.status_code == 200
    login_payload = login.json()
    user = login_payload['usuario']
    assert user['tipo'] == 'visitante'
    assert login_payload['session_started_at'] is not None
    assert isinstance(login_payload['session_duration_ms'], (int, float))
    assert client.cookies

    sess = client.get('/api/v1/auth/session')
    assert sess.status_code == 200
    sess_payload = sess.json()
    assert (
        sess_payload['session_started_at']
        == login_payload['session_started_at']
    )
    assert isinstance(sess_payload['session_duration_ms'], (int, float))
    assert 0 < sess_payload['visitor_remaining_ms'] <= 2 * 60 * 60 * 1000
    sess_again = client.get('/api/v1/auth/session').json()
    assert (
        sess_again['visitor_remaining_ms']
        <= sess_payload['visitor_remaining_ms']
    )

    trip_id = str(uuid4())
    trip: dict[str, Any] = {
        'id': trip_id,
        'criado_em': '2026-01-01T00:00:00+00:00',
        'origem': 'Recife - PE',
        'destino': 'Salvador - BA',
        'clima': {'temperatura': 'N/D', 'umidade': 'N/D', 'vento': 'N/D'},
        'percurso': {'distancia': 'N/D', 'tempo': 'N/D'},
        'dicas_destino': 'Guia legado',
        'diagnostico_ia': {'motivo': 'chave_ausente'},
    }

    async def fake_plan_trip(form, **kwargs):
        return trip

    monkeypatch.setattr(trips_router, 'plan_trip', fake_plan_trip)
    created = client.post(
        '/api/v1/roteiros/planejar',
        json={
            'origem_cidade': 'Recife',
            'origem_uf': 'PE',
            'destino_cidade': 'Salvador',
            'destino_uf': 'BA',
        },
    )
    assert created.status_code == 200
    assert created.json() == {'viagem': trip, 'aviso': None}

    listed = client.get('/api/v1/roteiros/minhas-viagens')
    assert listed.status_code == 200
    listed_trip = listed.json()['viagens'][0]
    assert {key: listed_trip[key] for key in trip} == trip
    assert listed_trip['atrativos_fonte'] == 'catalogo_local'
    assert listed_trip['atrativos']

    deleted = client.delete(f'/api/v1/roteiros/{trip_id}')
    assert deleted.status_code == 204
    assert client.get('/api/v1/roteiros/minhas-viagens').json() == {
        'viagens': []
    }

    logged_out = client.post('/api/v1/auth/logout')
    assert logged_out.status_code == 204
    assert client.get('/api/v1/auth/session').json()['usuario'] is None
    assert stored_trips(db_session_factory, user['id']) == []


def test_spoofed_user_header_does_not_authenticate(client: TestClient) -> None:
    response = client.get(
        '/api/v1/roteiros/minhas-viagens',
        headers={'X-User-Id': 'another-user'},
    )
    assert response.status_code == 401


def test_session_includes_operational_metrics_for_authenticated_visitor(
    client: TestClient,
    db_session_factory: async_sessionmaker[AsyncSession],
    local_user: User,
) -> None:
    no_session = client.get('/api/v1/auth/session')
    assert no_session.status_code == 200
    assert no_session.json()['telemetria_operacional'] is None

    seed_trip(
        db_session_factory,
        local_user.id,
        {'origem': 'Recife', 'destino': 'Natal'},
    )
    visitor = client.post('/api/v1/auth/visitor')
    assert visitor.status_code == 200
    # Viagem de visitante não entra no total persistido.
    seed_trip(
        db_session_factory,
        visitor.json()['usuario']['id'],
        {'origem': 'Recife', 'destino': 'Olinda'},
    )
    session = client.get('/api/v1/auth/session')
    assert session.status_code == 200
    metrics = session.json()['telemetria_operacional']
    assert isinstance(metrics['uptime_seconds'], (int, float))
    assert metrics['uptime_seconds'] >= 0
    assert metrics['total_roteiros_persistidos'] == 1
    operational = client.get('/api/v1/operacao/telemetria')
    assert operational.status_code == 200
    assert operational.json()['total_roteiros_persistidos'] == 1


def test_google_auth_maps_verified_profile_to_session(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    import app.routers.auth as auth_router

    async def fake_verify(client, credential, *, google_client_id):
        assert credential == 'valid-credential'
        assert google_client_id
        return {
            'sub': 'google-user-1',
            'name': 'Ana',
            'email': 'ana@example.test',
            'picture': 'https://example.test/ana.png',
        }

    monkeypatch.setattr(auth_router, 'verify_google_token', fake_verify)
    response = client.post(
        '/api/v1/auth/google', json={'credential': 'valid-credential'}
    )
    assert response.status_code == 200
    usuario = response.json()['usuario']
    assert usuario['id'].isdigit()
    assert usuario == {
        'id': usuario['id'],
        'nome': 'Ana',
        'email': 'ana@example.test',
        'foto': 'https://example.test/ana.png',
        'tipo': 'google',
    }
    assert client.cookies.get(ACCESS_TOKEN_COOKIE)
    assert (
        client.get('/api/v1/auth/session').json()['usuario']['id']
        == (usuario['id'])
    )


def test_google_session_can_be_restored_after_visitor_mode(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    db_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    import app.routers.auth as auth_router

    async def fake_verify(client, credential, *, google_client_id):
        return {
            'sub': 'google-user-restore',
            'name': 'Ana',
            'email': 'ana@example.test',
        }

    monkeypatch.setattr(auth_router, 'verify_google_token', fake_verify)
    google_login = client.post(
        '/api/v1/auth/google', json={'credential': 'verified'}
    )
    assert google_login.status_code == 200
    google_user = google_login.json()['usuario']
    google_id = google_user['id']
    google_trip = seed_trip(
        db_session_factory, google_id, {'origem': 'Recife'}
    )

    visitor = client.post('/api/v1/auth/visitor').json()['usuario']
    visitor_trip = seed_trip(
        db_session_factory, visitor['id'], {'origem': 'Natal'}
    )
    assert client.get('/api/v1/roteiros/minhas-viagens').json() == {
        'viagens': [visitor_trip]
    }

    reloaded_session = client.get('/api/v1/auth/session')
    assert reloaded_session.json()['usuario']['tipo'] == 'visitante'
    restored = client.post('/api/v1/auth/restore-google')

    assert restored.status_code == 200
    assert restored.json()['usuario']['id'] == google_id
    assert client.get('/api/v1/roteiros/minhas-viagens').json() == {
        'viagens': [google_trip]
    }
    assert stored_trips(db_session_factory, visitor['id']) == []


def test_google_restore_requires_an_unexpired_signed_session(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import app.routers.auth as auth_router

    async def fake_verify(client, credential, *, google_client_id):
        return {'sub': 'google-user-expiring', 'name': 'Ana'}

    monkeypatch.setattr(auth_router, 'verify_google_token', fake_verify)
    with freeze_time('2026-12-16T12:00:00+00:00') as frozen:
        assert (
            client.post(
                '/api/v1/auth/google', json={'credential': 'verified'}
            ).status_code
            == 200
        )
        assert client.post('/api/v1/auth/visitor').status_code == 200
        frozen.tick(timedelta(hours=2, seconds=1))

        expired = client.post('/api/v1/auth/restore-google')
        assert expired.status_code == 401
        assert client.get('/api/v1/auth/session').json()['usuario'] is None


def test_google_restore_is_revoked_by_account_switch_and_logout(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import app.routers.auth as auth_router

    async def fake_verify(client, credential, *, google_client_id):
        return {'sub': f'google-{credential}', 'name': credential}

    monkeypatch.setattr(auth_router, 'verify_google_token', fake_verify)
    client.post('/api/v1/auth/google', json={'credential': 'one'})
    client.post('/api/v1/auth/visitor')
    two_id = client.post(
        '/api/v1/auth/google', json={'credential': 'two'}
    ).json()['usuario']['id']
    assert client.post('/api/v1/auth/restore-google').status_code == 401
    assert client.get('/api/v1/auth/session').json()['usuario']['id'] == two_id

    client.post('/api/v1/auth/visitor')
    assert client.post('/api/v1/auth/logout').status_code == 204
    assert client.post('/api/v1/auth/restore-google').status_code == 401


@pytest.mark.parametrize('transition', ['logout', 'troca', 'restauracao'])
def test_cookies_anteriores_nao_restauram_sessao(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, transition: str
) -> None:
    import app.routers.auth as auth_router

    async def fake_verify(client, credential, *, google_client_id):
        return {'sub': f'google-{credential}', 'name': 'Usuário'}

    monkeypatch.setattr(auth_router, 'verify_google_token', fake_verify)
    assert (
        client.post(
            '/api/v1/auth/google', json={'credential': 'one'}
        ).status_code
        == 200
    )
    assert client.post('/api/v1/auth/visitor').status_code == 200
    visitor_cookie = client.cookies.get(ACCESS_TOKEN_COOKIE)
    if transition == 'logout':
        assert client.post('/api/v1/auth/logout').status_code == 204
        assert client.get('/api/v1/auth/session').json()['usuario'] is None
    elif transition == 'troca':
        assert (
            client.post(
                '/api/v1/auth/google', json={'credential': 'two'}
            ).status_code
            == 200
        )
    else:
        assert client.post('/api/v1/auth/restore-google').status_code == 200
    client.cookies.clear()
    assert visitor_cookie is not None
    client.cookies.set(ACCESS_TOKEN_COOKIE, visitor_cookie)
    assert client.post('/api/v1/auth/restore-google').status_code == 401
    assert client.get('/api/v1/roteiros/minhas-viagens').status_code == 401


def test_expired_visitor_session_is_cleared(client: TestClient) -> None:
    with freeze_time('2026-12-16T12:00:00+00:00') as frozen:
        login = client.post('/api/v1/auth/visitor')
        assert login.status_code == 200

        frozen.tick(timedelta(hours=2, seconds=1))
        session = client.get('/api/v1/auth/session')
        assert session.json()['usuario'] is None
        assert client.get('/api/v1/roteiros/minhas-viagens').status_code == 401
