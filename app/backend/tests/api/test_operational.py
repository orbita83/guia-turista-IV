"""Rotas operacionais: probes, cabeçalhos e telemetria."""

from __future__ import annotations

from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.dependencies import (
    get_session_factory,
)
from app.main import app


def test_operational_endpoints_and_request_headers(
    client: TestClient,
    db_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    app.dependency_overrides[get_session_factory] = lambda: db_session_factory
    response = client.get(
        '/healthz', headers={'X-Request-ID': 'request-test-1'}
    )
    assert response.status_code == 200
    assert response.json() == {'status': 'ok'}
    assert response.headers['X-Request-ID'] == 'request-test-1'
    assert response.headers['X-Process-Time'].endswith('ms')

    assert client.get('/readyz').json() == {'status': 'ready'}


def test_operational_telemetry_requires_session_and_returns_real_numbers(
    client: TestClient,
) -> None:
    unauthorized = client.get('/api/v1/operacao/telemetria')
    assert unauthorized.status_code == 401

    assert client.post('/api/v1/auth/visitor').status_code == 200
    response = client.get('/api/v1/operacao/telemetria')
    assert response.status_code == 200
    payload = response.json()
    assert isinstance(payload['uptime_seconds'], (int, float))
    assert payload['uptime_seconds'] >= 0
    assert isinstance(payload['total_roteiros_persistidos'], int)
    assert payload['total_roteiros_persistidos'] >= 0
    assert payload['requisicoes_http_ativas'] >= 1
