"""Histórico de viagens: atrativos, visitas, exportação e exclusão."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models import User
from tests.conftest import (
    seed_trip,
    stored_payloads,
    stored_trips,
)


def test_trip_endpoints_require_a_backend_session(client: TestClient) -> None:
    assert client.get('/api/v1/roteiros/minhas-viagens').status_code == 401
    assert (
        client.post(
            '/api/v1/roteiros/planejar',
            json={
                'origem_cidade': 'Recife',
                'origem_uf': 'PE',
                'destino_cidade': 'Salvador',
                'destino_uf': 'BA',
            },
        ).status_code
        == 401
    )


def test_cors_permite_patch_de_visitas_para_origem_permitida(
    client: TestClient,
) -> None:
    response = client.options(
        '/api/v1/roteiros/trip-1/visitas',
        headers={
            'Origin': 'http://localhost:5173',
            'Access-Control-Request-Method': 'PATCH',
            'Access-Control-Request-Headers': 'content-type',
        },
    )
    assert response.status_code == 200
    assert (
        response.headers['access-control-allow-origin']
        == 'http://localhost:5173'
    )
    assert 'PATCH' in response.headers['access-control-allow-methods']
    assert response.headers['access-control-allow-credentials'] == 'true'


def test_catalogo_atrativos_nao_confunde_destinos_homonimos() -> None:
    from app.services.atrativos import atrativos_por_destino

    assert atrativos_por_destino('São Paulo', 'SP')
    assert atrativos_por_destino('São Paulo', 'MG') == []
    assert atrativos_por_destino('São Paulo do Potengi', 'RN') == []


def test_catalogo_abaiara_usa_lugares_documentados_sem_inventar_restaurantes() -> (
    None
):
    from app.services.atrativos import atrativos_por_destino

    places = atrativos_por_destino('Abaiara', 'CE')
    assert {item['id'] for item in places} == {
        'abaiara-praca-igreja-matriz',
        'abaiara-mercado-publico',
    }
    assert all(item['categoria'] != 'gastronomia' for item in places)
    assert atrativos_por_destino('Abaiara', 'PE') == []
    natal = atrativos_por_destino('Natal', 'RN')
    assert len(natal) == 10
    assert sum(item['categoria'] == 'gastronomia' for item in natal) == 5


def test_historico_legado_recebe_catalogo_sem_alterar_dados(
    client: TestClient, db_session_factory: async_sessionmaker[AsyncSession]
) -> None:
    user = client.post('/api/v1/auth/visitor').json()['usuario']
    legacy = {
        'destino': 'Recife - PE',
        'atrativos_visitados_ids': ['atrativo-1'],
    }
    seed_trip(db_session_factory, user['id'], legacy)
    trip = client.get('/api/v1/roteiros/minhas-viagens').json()['viagens'][0]
    assert trip['atrativos'][0]['id'] == 'atrativo-1'
    assert trip['atrativos_visitados_ids'] == ['atrativo-1']
    assert trip['atrativos_fonte'] == 'catalogo_local'
    assert (
        'atrativos' not in stored_payloads(db_session_factory, user['id'])[0]
    )


def test_abaiara_legada_recebe_locais_e_aceita_visita_somente_de_id_catalogado(
    client: TestClient, db_session_factory: async_sessionmaker[AsyncSession]
) -> None:
    user = client.post('/api/v1/auth/visitor').json()['usuario']
    seeded = seed_trip(
        db_session_factory, user['id'], {'destino': 'Abaiara - CE'}
    )
    trip = client.get('/api/v1/roteiros/minhas-viagens').json()['viagens'][0]
    assert len(trip['atrativos']) == 2
    path = f'/api/v1/roteiros/{seeded["id"]}/visitas'
    assert (
        client.patch(
            path, json={'atrativo_id': 'nao-catalogado', 'visitado': True}
        ).status_code
        == 422
    )
    response = client.patch(
        path,
        json={'atrativo_id': 'abaiara-praca-igreja-matriz', 'visitado': True},
    )
    assert response.status_code == 200
    assert response.json()['atrativos_visitados_ids'] == [
        'abaiara-praca-igreja-matriz'
    ]
    assert client.get('/api/v1/roteiros/minhas-viagens').json()['viagens'][0][
        'atrativos_visitados_ids'
    ] == ['abaiara-praca-igreja-matriz']


def test_attraction_visit_patch_persists_only_for_active_users(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    db_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    import app.routers.auth as auth_router

    async def fake_verify(client, credential, *, google_client_id):
        return {'sub': f'google-{credential}', 'name': credential}

    monkeypatch.setattr(auth_router, 'verify_google_token', fake_verify)

    other_user = client.post(
        '/api/v1/auth/google', json={'credential': 'other'}
    ).json()['usuario']
    other_id = other_user['id']
    other_trip = seed_trip(
        db_session_factory, other_id, {'atrativos': [{'id': 'poi-1'}]}
    )

    owner_user = client.post(
        '/api/v1/auth/google', json={'credential': 'owner'}
    ).json()['usuario']
    owner_id = owner_user['id']
    owner_trip = seed_trip(
        db_session_factory, owner_id, {'atrativos': [{'id': 'poi-1'}]}
    )
    owner_path = f'/api/v1/roteiros/{owner_trip["id"]}/visitas'
    client.cookies.clear()
    unauthorized = client.patch(
        owner_path, json={'atrativo_id': 'poi-1', 'visitado': True}
    )
    assert unauthorized.status_code == 401
    client.post('/api/v1/auth/google', json={'credential': 'owner'})

    updated = client.patch(
        owner_path, json={'atrativo_id': 'poi-1', 'visitado': True}
    )
    assert updated.status_code == 200
    assert updated.json() == {
        'roteiro_id': owner_trip['id'],
        'atrativo_id': 'poi-1',
        'visitado': True,
        'atrativos_visitados_ids': ['poi-1'],
    }
    assert stored_trips(db_session_factory, owner_id)[0][
        'atrativos_visitados_ids'
    ] == ['poi-1']
    assert stored_trips(db_session_factory, other_id) == [other_trip]
    assert (
        client.patch(
            f'/api/v1/roteiros/{other_trip["id"]}/visitas',
            json={'atrativo_id': 'poi-1', 'visitado': True},
        ).status_code
        == 404
    )
    assert (
        client.patch(
            '/api/v1/roteiros/nao-e-uuid/visitas',
            json={'atrativo_id': 'poi-1', 'visitado': True},
        ).status_code
        == 404
    )
    assert (
        client.patch(
            owner_path, json={'atrativo_id': '  ', 'visitado': True}
        ).status_code
        == 422
    )


def test_visitas_sao_idempotentes_e_recarregadas_no_historico(
    client: TestClient, db_session_factory: async_sessionmaker[AsyncSession]
) -> None:
    visitor = client.post('/api/v1/auth/visitor').json()['usuario']
    seeded = seed_trip(
        db_session_factory, visitor['id'], {'atrativos': [{'id': 'poi-1'}]}
    )
    path = f'/api/v1/roteiros/{seeded["id"]}/visitas'
    for _ in range(2):
        response = client.patch(
            path, json={'atrativo_id': 'poi-1', 'visitado': True}
        )
        assert response.json()['atrativos_visitados_ids'] == ['poi-1']
    assert client.get('/api/v1/roteiros/minhas-viagens').json()['viagens'][0][
        'atrativos_visitados_ids'
    ] == ['poi-1']
    for _ in range(2):
        response = client.patch(
            path, json={'atrativo_id': 'poi-1', 'visitado': False}
        )
        assert response.json()['atrativos_visitados_ids'] == []
    assert (
        client.get('/api/v1/roteiros/minhas-viagens').json()['viagens'][0][
            'atrativos_visitados_ids'
        ]
        == []
    )


def test_json_export_preserves_metadata_and_only_exposes_active_user(
    client: TestClient,
    db_session_factory: async_sessionmaker[AsyncSession],
    local_user: User,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import app.routers.auth as auth_router

    async def fake_verify(client, credential, *, google_client_id):
        return {
            'sub': 'google-user-1',
            'name': 'Ana',
            'email': 'ana@example.test',
        }

    monkeypatch.setattr(auth_router, 'verify_google_token', fake_verify)
    login = client.post('/api/v1/auth/google', json={'credential': 'cred'})
    owner = login.json()['usuario']
    owner_id = owner['id']
    own = seed_trip(
        db_session_factory, owner_id, {'origem': 'Recife', 'destino': 'Natal'}
    )
    private = seed_trip(
        db_session_factory,
        local_user.id,
        {'origem': 'Privado', 'destino': 'Privado'},
    )
    response = client.get('/api/v1/roteiros/minhas-viagens/json')

    assert response.status_code == 200
    exported = response.json()
    assert exported['versao_schema'] == '1.0'
    assert exported['total_usuarios'] == 1
    assert exported['total_roteiros'] == 1
    assert set(exported['usuarios']) == {owner_id}
    assert exported['usuarios'][owner_id]['roteiros'][0]['id'] == own['id']
    assert private['id'] not in response.text
    assert 'Privado' not in response.text


def test_json_export_de_visitante_sem_viagens_mantem_os_campos_legados(
    client: TestClient,
) -> None:
    visitor = client.post('/api/v1/auth/visitor').json()['usuario']

    response = client.get('/api/v1/roteiros/minhas-viagens/json')

    assert response.status_code == 200
    exported = response.json()
    assert set(exported) == {
        'versao_schema',
        'descricao',
        'atualizado_em',
        'total_usuarios',
        'total_roteiros',
        'provedores',
        'usuarios',
    }
    assert exported['total_roteiros'] == 0
    assert exported['usuarios'] == {
        visitor['id']: {
            'perfil': {
                'id': visitor['id'],
                'nome': visitor['nome'],
                'email': '',
                'foto': '',
                'tipo': 'visitante',
            },
            'roteiros': [],
        }
    }


def test_remover_viagem_de_outro_usuario_responde_204_sem_apagar(
    client: TestClient, db_session_factory: async_sessionmaker[AsyncSession]
) -> None:
    owner = client.post('/api/v1/auth/visitor').json()['usuario']
    trip = seed_trip(db_session_factory, owner['id'], {'destino': 'Natal'})
    client.cookies.clear()
    intruder = client.post('/api/v1/auth/visitor').json()['usuario']

    response = client.delete(f'/api/v1/roteiros/{trip["id"]}')
    malformed = client.delete('/api/v1/roteiros/nao-e-uuid')

    assert intruder['id'] != owner['id']
    assert response.status_code == malformed.status_code == 204
    assert [
        t['id'] for t in stored_trips(db_session_factory, owner['id'])
    ] == [trip['id']]


def _heavy_trip(label: str) -> dict[str, object]:
    geometry = [[-8.0 + i / 10000, -35.0] for i in range(3000)]
    return {
        'origem': label,
        'destino': 'Natal - RN',
        'percurso': {
            'distancia': '290 km',
            'tempo': '4h',
            'geometria': geometry,
            'alternativas': [{'geometria': geometry}],
            'altimetria': {'pontos': geometry},
            'perfilElevacao': geometry,
        },
        'rotas': [{'coordenadas': geometry}],
    }


def test_lista_de_cinco_viagens_nao_leva_tracado_nem_relevo(
    client: TestClient, db_session_factory: async_sessionmaker[AsyncSession]
) -> None:
    user = client.post('/api/v1/auth/visitor').json()['usuario']
    for index in range(5):
        seed_trip(db_session_factory, user['id'], _heavy_trip(f'T{index}'))

    response = client.get('/api/v1/roteiros/minhas-viagens')

    assert len(response.content) < 50_000
    trips = response.json()['viagens']
    assert len(trips) == 5
    assert all('rotas' not in trip for trip in trips)
    assert trips[0]['percurso'] == {'distancia': '290 km', 'tempo': '4h'}


def test_viagem_consultada_por_id_vem_completa(
    client: TestClient, db_session_factory: async_sessionmaker[AsyncSession]
) -> None:
    user = client.post('/api/v1/auth/visitor').json()['usuario']
    seeded = seed_trip(db_session_factory, user['id'], _heavy_trip('Recife'))

    response = client.get(f'/api/v1/roteiros/{seeded["id"]}')

    assert response.status_code == 200
    assert response.json()['viagem']['percurso'] == seeded['percurso']
    assert response.json()['viagem']['rotas'] == seeded['rotas']


@pytest.mark.parametrize(
    'trip_id', ['nao-e-uuid', '00000000-0000-0000-0000-000000000000']
)
def test_consultar_viagem_inexistente_retorna_404(
    client: TestClient, trip_id: str
) -> None:
    client.post('/api/v1/auth/visitor')

    response = client.get(f'/api/v1/roteiros/{trip_id}')

    assert response.status_code == 404
    assert response.json() == {'detail': 'Roteiro não encontrado.'}


def test_lista_pagina_da_mais_recente_para_a_mais_antiga(
    client: TestClient, db_session_factory: async_sessionmaker[AsyncSession]
) -> None:
    user = client.post('/api/v1/auth/visitor').json()['usuario']
    ids = [
        seed_trip(db_session_factory, user['id'], {'origem': str(n)})['id']
        for n in range(3)
    ]

    response = client.get('/api/v1/roteiros/minhas-viagens?offset=1&limit=1')

    assert [trip['id'] for trip in response.json()['viagens']] == [ids[1]]


@pytest.mark.parametrize(
    'query', ['offset=-1', 'limit=0', 'limit=101', 'pagina=2']
)
def test_paginacao_invalida_retorna_422(
    client: TestClient, query: str
) -> None:
    client.post('/api/v1/auth/visitor')

    response = client.get(f'/api/v1/roteiros/minhas-viagens?{query}')

    assert response.status_code == 422
