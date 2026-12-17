import logging
from datetime import timedelta

from fastapi.testclient import TestClient
from freezegun import freeze_time

from app.core.storage import TripStorage
from app.dependencies import get_session_factory, get_storage
from app.main import app


def test_logout_clears_session_even_when_visitor_storage_cleanup_fails(
    tmp_path, monkeypatch, caplog, db_session_factory
) -> None:
    storage = TripStorage(tmp_path / 'trips.json')
    app.dependency_overrides[get_session_factory] = lambda: db_session_factory
    app.dependency_overrides[get_storage] = lambda: storage
    try:
        with TestClient(app) as client:
            app.state.trip_storage = storage
            assert client.post('/api/v1/auth/visitor').status_code == 200

            def fail_cleanup(user_id: str) -> None:
                raise OSError('detalhe interno sensivel')

            monkeypatch.setattr(storage, 'forget_visitor', fail_cleanup)
            with caplog.at_level(logging.WARNING):
                logout = client.post('/api/v1/auth/logout')

            assert logout.status_code == 204
            assert 'detalhe interno' not in logout.text
            assert 'OSError' in caplog.text
            response = client.get('/api/v1/roteiros/minhas-viagens')
            assert response.status_code == 401
    finally:
        app.dependency_overrides.clear()


def test_expired_visitor_session_is_rejected(
    tmp_path, db_session_factory
) -> None:
    storage = TripStorage(tmp_path / 'trips.json')
    app.dependency_overrides[get_session_factory] = lambda: db_session_factory
    app.dependency_overrides[get_storage] = lambda: storage
    try:
        with freeze_time('2026-12-16T12:00:00+00:00') as frozen:
            with TestClient(app) as client:
                app.state.trip_storage = storage
                assert client.post('/api/v1/auth/visitor').status_code == 200
                frozen.tick(timedelta(hours=2, seconds=1))

                response = client.get('/api/v1/roteiros/minhas-viagens')
                assert response.status_code == 401
                assert response.headers['www-authenticate'] == 'Bearer'
                session = client.get('/api/v1/auth/session')
                assert session.json()['usuario'] is None
    finally:
        app.dependency_overrides.clear()
