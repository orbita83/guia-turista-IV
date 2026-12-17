"""Tabela de autorização do ARCHITECTURE.md (seção 5): um teste por célula.

As células "próprio usuário" de `POST /roteiros/planejar` e
`POST /roteiros/stream-guia` exigem simular o pipeline inteiro e ficam nos
testes que já fazem isso:

- planejar, em `test_trips_planning.py`:
  `test_planning_persists_once_in_background_after_response`;
- stream-guia, em `test_streaming.py`:
  `test_real_visitor_cookie_can_stream_without_creating_trip`.
"""

from http import HTTPStatus
from typing import Any

import httpx
import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import User
from app.repositories import TripRepository
from app.services.trip_service import TripService
from tests.conftest import access_token_for, bearer

NEW_ACCOUNT = {
    'nome': 'Conta Nova',
    'email': 'conta.nova@example.com',
    'senha': 'senha-nova-123',
}
UPDATED_ACCOUNT = {
    'nome': 'Nome Trocado',
    'email': 'trocado@example.com',
    'senha': 'senha-trocada-123',
}
CATALOG_DESTINATION = 'Abaiara - CE'
CATALOG_ATTRACTION = 'abaiara-praca-igreja-matriz'
VISIT = {'atrativo_id': CATALOG_ATTRACTION, 'visitado': True}

GPX = ('GET', '/api/v1/roteiros/{trip}/exportar/gpx')
VISITS = ('PATCH', '/api/v1/roteiros/{trip}/visitas')
DELETE_TRIP = ('DELETE', '/api/v1/roteiros/{trip}')
DETAIL = ('GET', '/api/v1/roteiros/{trip}')


async def _seed_trip(session: AsyncSession, user: User) -> dict[str, Any]:
    service = TripService(session, TripRepository(session))
    return await service.create_trip(
        user.id,
        {
            'origem': 'Recife - PE',
            'destino': CATALOG_DESTINATION,
            'percurso': {'geometria': [[-8.05, -34.88], [-7.3, -39.0]]},
        },
    )


async def _trip_ids(session: AsyncSession, user: User) -> list[str]:
    service = TripService(session, TripRepository(session))
    return [trip['id'] for trip in await service.list_trips(user.id)]


def _request_kwargs(method: str) -> dict[str, Any]:
    return {'json': VISIT} if method == 'PATCH' else {}


# Sem token: toda rota protegida responde 401 com o desafio Bearer.


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ('method', 'path'),
    [
        ('GET', '/api/v1/usuarios/me'),
        ('GET', '/api/v1/usuarios/{user}'),
        ('PUT', '/api/v1/usuarios/{user}'),
        ('DELETE', '/api/v1/usuarios/{user}'),
        ('POST', '/api/v1/auth/refresh_token'),
        ('POST', '/api/v1/roteiros/planejar'),
        ('POST', '/api/v1/roteiros/stream-guia'),
        ('GET', '/api/v1/roteiros/minhas-viagens'),
        ('GET', '/api/v1/roteiros/{trip}'),
        ('GET', '/api/v1/roteiros/{trip}/exportar/gpx'),
        ('PATCH', '/api/v1/roteiros/{trip}/visitas'),
        ('DELETE', '/api/v1/roteiros/{trip}'),
    ],
)
async def test_rota_protegida_sem_token_retorna_401(
    api: httpx.AsyncClient,
    db_session: AsyncSession,
    local_user: User,
    method: str,
    path: str,
) -> None:
    trip = await _seed_trip(db_session, local_user)
    url = path.format(user=local_user.id, trip=trip['id'])
    body = {'PUT': UPDATED_ACCOUNT, 'PATCH': VISIT}.get(method)

    response = await api.request(method, url, json=body)

    assert response.status_code == HTTPStatus.UNAUTHORIZED
    assert response.headers['www-authenticate'] == 'Bearer'


@pytest.mark.asyncio
async def test_cadastro_sem_token_retorna_201(api: httpx.AsyncClient) -> None:
    response = await api.post('/api/v1/usuarios/', json=NEW_ACCOUNT)

    assert response.status_code == HTTPStatus.CREATED


@pytest.mark.asyncio
async def test_cadastro_com_token_de_outra_conta_retorna_201(
    api: httpx.AsyncClient, other_user: User
) -> None:
    response = await api.post(
        '/api/v1/usuarios/',
        json=NEW_ACCOUNT,
        headers=bearer(access_token_for(other_user.id)),
    )

    assert response.status_code == HTTPStatus.CREATED


# Outro usuário: conta alheia responde 403 antes de consultar o alvo.


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ('method', 'body'),
    [
        pytest.param('GET', None, id='consultar'),
        pytest.param('PUT', UPDATED_ACCOUNT, id='atualizar'),
        pytest.param('DELETE', None, id='remover'),
    ],
)
async def test_conta_de_outro_usuario_retorna_403(
    api: httpx.AsyncClient,
    local_user: User,
    other_user: User,
    method: str,
    body: dict[str, str] | None,
) -> None:
    response = await api.request(
        method,
        f'/api/v1/usuarios/{other_user.id}',
        json=body,
        headers=bearer(access_token_for(local_user.id)),
    )

    assert response.status_code == HTTPStatus.FORBIDDEN


@pytest.mark.asyncio
@pytest.mark.parametrize(
    'route', [DETAIL, GPX, VISITS], ids=['consultar', 'gpx', 'visitas']
)
async def test_viagem_de_outro_usuario_retorna_404(
    api: httpx.AsyncClient,
    db_session: AsyncSession,
    local_user: User,
    other_user: User,
    route: tuple[str, str],
) -> None:
    method, path = route
    trip = await _seed_trip(db_session, other_user)

    response = await api.request(
        method,
        path.format(trip=trip['id']),
        headers=bearer(access_token_for(local_user.id)),
        **_request_kwargs(method),
    )

    assert response.status_code == HTTPStatus.NOT_FOUND
    assert response.json() == {'detail': 'Roteiro não encontrado.'}


@pytest.mark.asyncio
async def test_excluir_viagem_de_outro_usuario_retorna_204_sem_efeito(
    api: httpx.AsyncClient,
    db_session: AsyncSession,
    local_user: User,
    other_user: User,
) -> None:
    trip = await _seed_trip(db_session, other_user)

    response = await api.delete(
        f'/api/v1/roteiros/{trip["id"]}',
        headers=bearer(access_token_for(local_user.id)),
    )

    assert response.status_code == HTTPStatus.NO_CONTENT
    assert await _trip_ids(db_session, other_user) == [trip['id']]


# Próprio usuário.


@pytest.mark.asyncio
@pytest.mark.parametrize(
    'path', ['/api/v1/usuarios/me', '/api/v1/usuarios/{user}']
)
async def test_consultar_a_propria_conta_retorna_200(
    api: httpx.AsyncClient, local_user: User, path: str
) -> None:
    response = await api.get(
        path.format(user=local_user.id),
        headers=bearer(access_token_for(local_user.id)),
    )

    assert response.status_code == HTTPStatus.OK
    assert response.json()['id'] == str(local_user.id)


@pytest.mark.asyncio
async def test_atualizar_a_propria_conta_retorna_200(
    api: httpx.AsyncClient, local_user: User
) -> None:
    response = await api.put(
        f'/api/v1/usuarios/{local_user.id}',
        json=UPDATED_ACCOUNT,
        headers=bearer(access_token_for(local_user.id)),
    )

    assert response.status_code == HTTPStatus.OK
    assert response.json()['nome'] == UPDATED_ACCOUNT['nome']


@pytest.mark.asyncio
async def test_remover_a_propria_conta_retorna_204(
    api: httpx.AsyncClient, local_user: User
) -> None:
    response = await api.delete(
        f'/api/v1/usuarios/{local_user.id}',
        headers=bearer(access_token_for(local_user.id)),
    )

    assert response.status_code == HTTPStatus.NO_CONTENT


@pytest.mark.asyncio
async def test_renovar_o_proprio_token_retorna_200(
    api: httpx.AsyncClient, local_user: User
) -> None:
    response = await api.post(
        '/api/v1/auth/refresh_token',
        headers=bearer(access_token_for(local_user.id)),
    )

    assert response.status_code == HTTPStatus.OK
    assert response.json()['token_type'] == 'bearer'


@pytest.mark.asyncio
async def test_minhas_viagens_retorna_200_so_com_as_proprias(
    api: httpx.AsyncClient,
    db_session: AsyncSession,
    local_user: User,
    other_user: User,
) -> None:
    own = await _seed_trip(db_session, local_user)
    await _seed_trip(db_session, other_user)

    response = await api.get(
        '/api/v1/roteiros/minhas-viagens',
        headers=bearer(access_token_for(local_user.id)),
    )

    assert response.status_code == HTTPStatus.OK
    assert [trip['id'] for trip in response.json()['viagens']] == [own['id']]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ('route', 'expected'),
    [
        pytest.param(DETAIL, HTTPStatus.OK, id='consultar'),
        pytest.param(GPX, HTTPStatus.OK, id='gpx'),
        pytest.param(VISITS, HTTPStatus.OK, id='visitas'),
        pytest.param(DELETE_TRIP, HTTPStatus.NO_CONTENT, id='excluir'),
    ],
)
async def test_rota_da_propria_viagem_responde_sucesso(
    api: httpx.AsyncClient,
    db_session: AsyncSession,
    local_user: User,
    route: tuple[str, str],
    expected: HTTPStatus,
) -> None:
    method, path = route
    trip = await _seed_trip(db_session, local_user)

    response = await api.request(
        method,
        path.format(trip=trip['id']),
        headers=bearer(access_token_for(local_user.id)),
        **_request_kwargs(method),
    )

    assert response.status_code == expected
