from collections.abc import AsyncIterator
from http import HTTPStatus
from unittest.mock import AsyncMock

import httpx
import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from sqlalchemy.exc import SQLAlchemyError

from app import main
from app.core.circuit_breaker import CircuitState
from app.dependencies import get_current_account, get_session_factory
from app.main import app
from app.routers import streaming
from tests.conftest import authenticated_account


@pytest.mark.asyncio
async def test_readyz_rejects_uninitialized_resources() -> None:
    empty_app = FastAPI()
    request = Request({
        'type': 'http',
        'app': empty_app,
        'path': '/readyz',
        'method': 'GET',
    })
    response = await main.readyz(request)
    assert response.status_code == 503


def test_readyz_accepts_initialized_resources(client: TestClient) -> None:
    response = client.get('/readyz')

    assert response.status_code == HTTPStatus.OK
    assert response.json() == {'status': 'ready'}


def test_readyz_retorna_503_e_healthz_200_quando_banco_indisponivel() -> None:
    class BrokenSession:
        async def __aenter__(self) -> BrokenSession:
            return self

        async def __aexit__(self, *args: object) -> None:
            return None

        @staticmethod
        async def execute(statement: object) -> None:
            raise SQLAlchemyError('banco indisponível')

    app.dependency_overrides[get_session_factory] = lambda: BrokenSession
    try:
        with TestClient(app) as client:
            healthz_response = client.get('/healthz')
            readyz_response = client.get('/readyz')
    finally:
        app.dependency_overrides.clear()

    assert healthz_response.status_code == HTTPStatus.OK
    assert healthz_response.json() == {'status': 'ok'}
    assert readyz_response.status_code == HTTPStatus.SERVICE_UNAVAILABLE
    assert readyz_response.json() == {'status': 'unavailable'}


def test_lifespan_encerra_engine_do_banco_no_shutdown(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    dispose_mock = AsyncMock()

    class FakeEngine:
        dispose = dispose_mock

    monkeypatch.setattr(main, 'create_engine', lambda url: FakeEngine())
    monkeypatch.setattr(
        main, 'create_session_factory', lambda engine: object()
    )

    with TestClient(app):
        pass

    dispose_mock.assert_awaited_once()


def test_lifespan_creates_circuit_breakers() -> None:
    with TestClient(app) as client:
        breakers = client.app.state.circuit_breakers  # type: ignore[attr-defined]
        assert set(breakers) == {'weather', 'guide'}
        assert all(b.state == CircuitState.CLOSED for b in breakers.values())


def test_circuits_endpoint_reports_state() -> None:
    with TestClient(app) as client:
        body = client.get('/circuits').json()
    names = {item['name'] for item in body['circuit_breakers']}
    assert names == {'weather', 'guide'}
    assert all(item['state'] == 'closed' for item in body['circuit_breakers'])


def test_metrics_endpoint_exposes_requests_and_breakers() -> None:
    with TestClient(app) as client:
        client.get('/healthz')
        response = client.get('/metrics')
    assert response.status_code == 200
    assert (
        'http_requests_total{method="GET",path="/healthz",status="200"}'
        in response.text
    )
    assert 'circuit_breaker_open{name="weather"} 0.0' in response.text
    assert 'http_requests_in_flight 1.0' in response.text
    assert main._current_active_http_requests() == 0


def test_valid_request_id_is_preserved_and_unsafe_one_is_replaced() -> None:
    with TestClient(app) as client:
        ok = client.get('/healthz', headers={'X-Request-ID': 'abc-123'})
        long = client.get('/healthz', headers={'X-Request-ID': 'x' * 500})
        weird = client.get('/healthz', headers={'X-Request-ID': 'a b<script>'})
    assert ok.headers['X-Request-ID'] == 'abc-123'
    assert long.headers['X-Request-ID'] != 'x' * 500
    assert len(long.headers['X-Request-ID']) <= 64
    assert weird.headers['X-Request-ID'] != 'a b<script>'


def test_http_client_is_closed_when_startup_fails(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    created: list[httpx.AsyncClient] = []

    class SpyClient(httpx.AsyncClient):
        def __init__(self, *args, **kwargs) -> None:
            super().__init__(*args, **kwargs)
            created.append(self)

    def broken_breakers() -> dict:
        raise RuntimeError('disjuntores indisponíveis')

    monkeypatch.setattr(main.httpx, 'AsyncClient', SpyClient)
    monkeypatch.setattr(main, 'build_circuit_breakers', broken_breakers)

    with (
        pytest.raises(RuntimeError, match='disjuntores indisponíveis'),
        TestClient(app),
    ):
        pass

    assert created
    assert created[0].is_closed


def test_http_client_is_closed_after_successful_lifespan() -> None:
    with TestClient(app) as client:
        http_client = client.app.state.http_client  # type: ignore[attr-defined]
        assert not http_client.is_closed

    assert http_client.is_closed


def test_gzip_comprime_openapi_quando_cliente_aceita_gzip() -> None:
    with TestClient(app) as client:
        response = client.get(
            '/openapi.json', headers={'Accept-Encoding': 'gzip'}
        )

    assert response.status_code == HTTPStatus.OK
    assert response.headers.get('content-encoding') == 'gzip'
    assert 'Accept-Encoding' in response.headers.get('vary', '')
    assert '/api/v1/roteiros/planejar' in response.json()['paths']


def test_gzip_nao_comprime_stream_sse(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sample_text = 'Dia 1 em Salvador. ' * 120

    async def fake_stream(
        *args: object, **kwargs: object
    ) -> AsyncIterator[tuple[str, dict[str, object]]]:
        yield ('chunk', {'chunk': sample_text, 'done': False})
        yield (
            'done',
            {
                'done': True,
                'text': sample_text,
                'diagnostico_ia': {'status': 'ok'},
            },
        )

    monkeypatch.setattr(
        streaming, 'stream_guide_with_diagnostics', fake_stream
    )
    monkeypatch.setattr(
        streaming, 'count_trips_in_own_session', AsyncMock(return_value=0)
    )
    app.dependency_overrides[get_current_account] = authenticated_account
    try:
        with TestClient(app) as client:
            response = client.post(
                '/api/v1/roteiros/stream-guia',
                json={'destino': 'Salvador, BA', 'dias_estadia': 2},
                headers={'Accept-Encoding': 'gzip'},
            )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == HTTPStatus.OK
    assert response.headers['content-type'].startswith('text/event-stream')
    assert 'content-encoding' not in response.headers
    assert 'event: done' in response.text
