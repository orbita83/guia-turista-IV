from datetime import timedelta

from fastapi.testclient import TestClient
from freezegun import freeze_time

from app.dependencies import get_session_factory
from app.main import app
from tests.conftest import seed_trip, stored_trips


def test_logout_de_visitante_apaga_as_viagens_dele_do_banco(
    db_session_factory,
) -> None:
    app.dependency_overrides[get_session_factory] = lambda: db_session_factory
    try:
        with TestClient(app) as client:
            visitor = client.post('/api/v1/auth/visitor')
            assert visitor.status_code == 200
            visitor_id = visitor.json()['usuario']['id']
            seed_trip(db_session_factory, visitor_id, {'destino': 'Olinda'})

            logout = client.post('/api/v1/auth/logout')

            assert logout.status_code == 204
            assert stored_trips(db_session_factory, visitor_id) == []
            response = client.get('/api/v1/roteiros/minhas-viagens')
            assert response.status_code == 401
    finally:
        app.dependency_overrides.clear()


def test_expired_visitor_session_is_rejected(db_session_factory) -> None:
    app.dependency_overrides[get_session_factory] = lambda: db_session_factory
    try:
        with freeze_time('2026-12-16T12:00:00+00:00') as frozen:
            with TestClient(app) as client:
                assert client.post('/api/v1/auth/visitor').status_code == 200
                frozen.tick(timedelta(hours=2, seconds=1))

                response = client.get('/api/v1/roteiros/minhas-viagens')
                assert response.status_code == 401
                assert response.headers['www-authenticate'] == 'Bearer'
                session = client.get('/api/v1/auth/session')
                assert session.json()['usuario'] is None
    finally:
        app.dependency_overrides.clear()
