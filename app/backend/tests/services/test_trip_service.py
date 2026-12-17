"""Testes de TripService e persistência em segundo plano no PostgreSQL."""

import logging
from typing import Any
from uuid import UUID, uuid4

import pytest
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.repositories import TripRepository
from app.services.atrativos import enriquecer_viagem_legada
from app.services.trip_service import (
    TripService,
    UnknownAttractionError,
    persist_trip_in_background,
)
from tests.factories import UserFactory


def _sample_trip_payload(trip_id: str) -> dict[str, Any]:
    return {
        'id': trip_id,
        'criado_em': '2026-03-01T10:00:00+00:00',
        'origem': 'Recife - PE',
        'destino': 'Salvador - BA',
        'atrativos': [
            {'id': 'pelourinho', 'nome': 'Pelourinho'},
            {'id': 'farol-barra', 'nome': 'Farol da Barra'},
        ],
        'atrativos_fonte': 'catalogo_local',
        'clima': {
            'temperatura': '29 °C',
            'umidade': '65%',
            'vento': '12 km/h',
        },
        'percurso': {'distancia': '839 km', 'tempo': '11h 20m'},
        'dicas_destino': 'Explore o centro histórico pela manhã.',
    }


@pytest.mark.asyncio
async def test_json_publicado_mantem_o_formato_legado_do_historico(
    db_session: AsyncSession,
) -> None:
    user = UserFactory.build(google=True)
    db_session.add(user)
    await db_session.commit()

    trip_id = str(uuid4())
    payload = _sample_trip_payload(trip_id)

    service = TripService(db_session, TripRepository(db_session))
    await service.create_trip(user.id, payload)

    assert await service.list_trips(user.id) == [
        enriquecer_viagem_legada(payload)
    ]

    pg_visited = await service.mark_attraction_visited(
        user.id, UUID(trip_id), 'pelourinho'
    )
    assert pg_visited == ['pelourinho']
    assert await service.list_trips(user.id) == [
        enriquecer_viagem_legada({
            **payload,
            'atrativos_visitados_ids': ['pelourinho'],
        })
    ]


@pytest.mark.asyncio
async def test_export_user_data_mantem_paridade_com_minhas_viagens_json(
    db_session: AsyncSession,
) -> None:
    user = UserFactory.build(google=True)
    db_session.add(user)
    await db_session.commit()

    profile = {
        'id': str(user.id),
        'nome': user.name,
        'email': user.email or '',
        'foto': user.picture_url or '',
        'tipo': 'google',
    }
    payload = _sample_trip_payload(str(uuid4()))

    expected = {
        'versao_schema': '1.0',
        'descricao': (
            'Base consolidada de roteiros turísticos e telemetria por usuário'
        ),
        'total_usuarios': 1,
        'total_roteiros': 1,
        'provedores': {
            'geocoding': 'Open-Meteo Geocoding API',
            'previsao_tempo': 'Open-Meteo Forecast API',
            'roteamento': 'OSRM Routing Engine',
            'inteligencia_artificial': 'Google Gemini (gemini-3.6-flash)',
        },
        'usuarios': {str(user.id): {'perfil': profile, 'roteiros': [payload]}},
    }

    service = TripService(db_session, TripRepository(db_session))
    await service.create_trip(user.id, payload)
    actual = await service.export_user_data(user)

    actual.pop('atualizado_em')
    assert actual == expected


@pytest.mark.asyncio
async def test_enriquece_viagem_legada_e_valida_atrativo_desconhecido(
    db_session: AsyncSession,
) -> None:
    user = UserFactory.build()
    db_session.add(user)
    await db_session.commit()

    service = TripService(db_session, TripRepository(db_session))
    created = await service.create_trip(
        user.id,
        {
            'id': str(uuid4()),
            'origem': 'Olinda - PE',
            'destino': 'Recife - PE',
        },
    )
    trip_uuid = UUID(created['id'])

    assert created['atrativos_fonte'] == 'catalogo_local'
    assert created['atrativos']

    with pytest.raises(
        UnknownAttractionError, match='Atrativo não pertence ao roteiro'
    ):
        await service.mark_attraction_visited(
            user.id, trip_uuid, 'atrativo-inexistente'
        )

    first_id = created['atrativos'][0]['id']
    assert await service.mark_attraction_visited(
        user.id, trip_uuid, first_id
    ) == [first_id]
    assert await service.mark_attraction_visited(
        user.id, trip_uuid, first_id
    ) == [first_id]
    assert (
        await service.unmark_attraction_visited(user.id, trip_uuid, first_id)
        == []
    )


@pytest.mark.asyncio
async def test_usuario_nao_le_altera_nem_remove_viagem_de_outro(
    db_session: AsyncSession,
) -> None:
    alice = UserFactory.build()
    bob = UserFactory.build()
    db_session.add_all([alice, bob])
    await db_session.commit()

    service = TripService(db_session, TripRepository(db_session))
    payload = _sample_trip_payload(str(uuid4()))
    created = await service.create_trip(alice.id, payload)
    trip_uuid = UUID(created['id'])

    assert await service.get_trip(bob.id, trip_uuid) is None
    assert (
        await service.mark_attraction_visited(bob.id, trip_uuid, 'pelourinho')
        is None
    )
    assert (
        await service.unmark_attraction_visited(
            bob.id, trip_uuid, 'pelourinho'
        )
        is None
    )
    assert await service.delete_trip(bob.id, trip_uuid) is False

    assert await service.count_for_user(alice.id) == 1
    assert await service.count_persisted() == 1
    assert await service.delete_trip(alice.id, trip_uuid) is True
    assert await service.get_trip(alice.id, trip_uuid) is None


@pytest.mark.asyncio
async def test_persist_trip_in_background_abre_propria_sessao(
    db_session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async with db_session_factory() as setup_session:
        user = UserFactory.build()
        setup_session.add(user)
        await setup_session.commit()
        user_id = user.id

    trip_id = str(uuid4())
    payload = _sample_trip_payload(trip_id)
    await persist_trip_in_background(
        db_session_factory, user_id, payload, request_id='req-123'
    )

    async with db_session_factory() as verify_session:
        service = TripService(verify_session, TripRepository(verify_session))
        saved = await service.get_trip(user_id, UUID(trip_id))
        assert saved == payload


@pytest.mark.asyncio
async def test_persist_trip_in_background_registra_log_quando_banco_falha(
    caplog: pytest.LogCaptureFixture,
) -> None:
    class FailingSession:
        def __init__(self) -> None:
            self.rolled_back = False

        async def __aenter__(self) -> FailingSession:
            return self

        async def __aexit__(self, *args: object) -> None:
            return None

        @staticmethod
        def add(obj: object) -> None:
            return None

        @staticmethod
        async def flush() -> None:
            raise SQLAlchemyError('erro simulado de banco')

        async def rollback(self) -> None:
            self.rolled_back = True

    session_instance = FailingSession()

    with caplog.at_level(logging.WARNING):
        await persist_trip_in_background(
            lambda: session_instance,  # type: ignore[arg-type]  # stub de sessão para falha simulada
            1,
            _sample_trip_payload(str(uuid4())),
            request_id='req-falha-42',
        )

    assert session_instance.rolled_back is True
    assert 'req-falha-42' in caplog.text
