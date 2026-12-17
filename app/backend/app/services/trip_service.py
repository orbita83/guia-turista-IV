"""Serviço de viagens persistidas no PostgreSQL e gravação em segundo plano."""

import logging
from copy import deepcopy
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models import Trip, User
from app.repositories.trip import TripRepository
from app.services.atrativos import enriquecer_viagem_legada

logger = logging.getLogger(__name__)

_HEAVY_ROUTE_FIELDS = frozenset({
    'geometria',
    'alternativas',
    'altimetria',
    'perfilElevacao',
})
_EXPORT_SCHEMA_VERSION = '1.0'
_EXPORT_DESCRIPTION = (
    'Base consolidada de roteiros turísticos e telemetria por usuário'
)
_EXPORT_PROVIDERS = {
    'geocoding': 'Open-Meteo Geocoding API',
    'previsao_tempo': 'Open-Meteo Forecast API',
    'roteamento': 'OSRM Routing Engine',
    'inteligencia_artificial': 'Google Gemini (gemini-3.6-flash)',
}


class UnknownAttractionError(ValueError):
    """Atrativo não pertence à lista persistida da viagem."""


def parse_trip_id(raw_id: str) -> UUID | None:
    """Converte o ID do caminho; ID malformado não identifica viagem."""
    try:
        return UUID(raw_id)
    except ValueError:
        return None


def _parse_trip_id(raw_id: object) -> UUID:
    """Converte um ID textual em UUID ou gera um novo quando ausente."""
    if isinstance(raw_id, UUID):
        return raw_id
    if isinstance(raw_id, str) and raw_id.strip():
        try:
            return UUID(raw_id.strip())
        except ValueError:
            return uuid4()
    return uuid4()


def _extract_initial_visited_ids(payload: dict[str, Any]) -> list[str]:
    """Extrai IDs de atrativos visitados sem duplicidade preservando ordem."""
    raw_ids = payload.get('atrativos_visitados_ids')
    if not isinstance(raw_ids, list):
        return []
    return list(
        dict.fromkeys(
            item.strip()
            for item in raw_ids
            if isinstance(item, str) and item.strip()
        )
    )


def _serialize_trip(trip: Trip, visited_ids: list[str]) -> dict[str, Any]:
    """Monta o JSON publicado da viagem usando colunas e visitas como fonte."""
    data = deepcopy(trip.payload)
    data['id'] = str(trip.id)
    data['origem'] = trip.origin
    data['destino'] = trip.destination
    if 'criado_em' not in data and trip.created_at is not None:
        data['criado_em'] = trip.created_at.isoformat()
    data = enriquecer_viagem_legada(data)
    if visited_ids or 'atrativos_visitados_ids' in data:
        data['atrativos_visitados_ids'] = list(visited_ids)
    return data


def _summarize_trip(trip: dict[str, Any]) -> dict[str, Any]:
    """Remove o traçado e o relevo, que só a viagem completa publica."""
    summary = {key: value for key, value in trip.items() if key != 'rotas'}
    route = summary.get('percurso')
    if isinstance(route, dict):
        summary['percurso'] = {
            key: value
            for key, value in route.items()
            if key not in _HEAVY_ROUTE_FIELDS
        }
    return summary


def _ensure_known_attraction(trip: Trip, attraction_id: str) -> None:
    """Valida se o atrativo pertence à lista da viagem enriquecida."""
    snapshot = deepcopy(trip.payload)
    snapshot['destino'] = trip.destination
    attractions = enriquecer_viagem_legada(snapshot).get('atrativos')
    if not isinstance(attractions, list) or not any(
        isinstance(item, dict) and item.get('id') == attraction_id
        for item in attractions
    ):
        raise UnknownAttractionError('Atrativo não pertence ao roteiro.')


def _user_profile_dict(user: User) -> dict[str, Any]:
    """Serializa o perfil mínimo do usuário para o envelope de exportação."""
    return {
        'id': str(user.id),
        'nome': user.name,
        'email': user.email or '',
        'foto': user.picture_url or '',
        'tipo': user.kind.value,
    }


class TripService:
    """Coordena transações, validações e montagem JSON de viagens."""

    def __init__(self, session: AsyncSession, trips: TripRepository) -> None:
        self._session = session
        self._trips = trips

    async def list_trip_summaries(
        self, user_id: int, *, offset: int, limit: int
    ) -> list[dict[str, Any]]:
        """Lista uma página de viagens sem traçado nem relevo."""
        trips = await self.list_trips(user_id, offset=offset, limit=limit)
        return [_summarize_trip(trip) for trip in trips]

    async def list_trips(
        self, user_id: int, *, offset: int = 0, limit: int | None = None
    ) -> list[dict[str, Any]]:
        """Lista viagens completas, da mais recente para a mais antiga."""
        trips = await self._trips.list_for_user(
            user_id, offset=offset, limit=limit
        )
        visits_by_trip = (
            await self._trips.list_visited_attraction_ids_for_trips([
                trip.id for trip in trips
            ])
        )
        return [
            _serialize_trip(trip, visits_by_trip.get(trip.id, []))
            for trip in trips
        ]

    async def get_trip(
        self, user_id: int, trip_id: UUID
    ) -> dict[str, Any] | None:
        """Retorna uma viagem do usuário no formato JSON publicado."""
        trip = await self._trips.get_for_user(user_id, trip_id)
        if trip is None:
            return None
        visited_ids = await self._trips.list_visited_attraction_ids(trip.id)
        return _serialize_trip(trip, visited_ids)

    async def create_trip(
        self, user_id: int, trip_data: dict[str, Any]
    ) -> dict[str, Any]:
        """Persiste uma nova viagem e visitas iniciais em transação."""
        trip_id = _parse_trip_id(trip_data.get('id'))
        payload = deepcopy(trip_data)
        payload['id'] = str(trip_id)
        origin = str(payload.get('origem') or '')
        destination = str(payload.get('destino') or '')
        initial_visited_ids = _extract_initial_visited_ids(payload)

        trip = Trip(
            id=trip_id,
            user_id=user_id,
            origin=origin,
            destination=destination,
            payload=payload,
        )
        self._trips.add(trip)
        await self._session.flush()
        for attraction_id in initial_visited_ids:
            await self._trips.mark_visited(trip.id, attraction_id)
        await self._session.commit()
        return _serialize_trip(trip, initial_visited_ids)

    async def delete_trip(self, user_id: int, trip_id: UUID) -> bool:
        """Remove uma viagem do usuário e confirma a transação."""
        deleted = await self._trips.delete_for_user(user_id, trip_id)
        await self._session.commit()
        return deleted

    async def mark_attraction_visited(
        self, user_id: int, trip_id: UUID, attraction_id: str
    ) -> list[str] | None:
        """Marca um atrativo como visitado na viagem do usuário."""
        trip = await self._trips.get_for_user(user_id, trip_id)
        if trip is None:
            return None
        _ensure_known_attraction(trip, attraction_id)
        await self._trips.mark_visited(trip.id, attraction_id)
        await self._session.commit()
        return await self._trips.list_visited_attraction_ids(trip.id)

    async def unmark_attraction_visited(
        self, user_id: int, trip_id: UUID, attraction_id: str
    ) -> list[str] | None:
        """Remove a marcação de visita de um atrativo na viagem do usuário."""
        trip = await self._trips.get_for_user(user_id, trip_id)
        if trip is None:
            return None
        _ensure_known_attraction(trip, attraction_id)
        await self._trips.unmark_visited(trip.id, attraction_id)
        if 'atrativos_visitados_ids' not in trip.payload:
            # Objeto novo: o ORM não vê alteração interna no JSONB (DB-13).
            # Mantém o campo no histórico depois do primeiro desmarcar, como
            # no JSON antigo.
            trip.payload = {**trip.payload, 'atrativos_visitados_ids': []}
        await self._session.commit()
        return await self._trips.list_visited_attraction_ids(trip.id)

    async def count_for_user(self, user_id: int) -> int:
        """Conta viagens pertencentes ao usuário."""
        return await self._trips.count_for_user(user_id)

    async def count_persisted(self) -> int:
        """Conta viagens persistidas globalmente, excluindo visitantes."""
        return await self._trips.count_persisted()

    async def export_user_data(
        self, user: User, profile: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        """Monta o envelope compatível com `/minhas-viagens/json`."""
        trips = await self.list_trips(user.id)
        user_key = str(user.id)
        user_profile = (
            deepcopy(profile)
            if profile is not None
            else _user_profile_dict(user)
        )
        return {
            'versao_schema': _EXPORT_SCHEMA_VERSION,
            'descricao': _EXPORT_DESCRIPTION,
            'atualizado_em': datetime.now(UTC).isoformat(),
            'total_usuarios': 1,
            'total_roteiros': len(trips),
            'provedores': deepcopy(_EXPORT_PROVIDERS),
            'usuarios': {
                user_key: {
                    'perfil': user_profile,
                    'roteiros': trips,
                }
            },
        }


async def persist_trip_in_background(
    session_factory: async_sessionmaker[AsyncSession],
    user_id: int,
    trip_data: dict[str, Any],
    *,
    request_id: str | None = None,
) -> None:
    """Persiste uma viagem em tarefa de fundo abrindo sua própria sessão."""
    async with session_factory() as session:
        service = TripService(session, TripRepository(session))
        try:
            await service.create_trip(user_id, trip_data)
        except (SQLAlchemyError, OSError) as exc:
            await session.rollback()
            logger.warning(
                'Falha ao persistir viagem em segundo plano '
                '(request_id=%s): %s',
                request_id or 'indisponivel',
                type(exc).__name__,
            )


async def count_trips_in_own_session(
    session_factory: async_sessionmaker[AsyncSession], user_id: int
) -> int:
    """Conta as viagens do usuário em sessão curta, encerrada antes do retorno.

    Usada pelo SSE, que não pode manter conexão do pool durante o stream.
    """
    async with session_factory() as session:
        service = TripService(session, TripRepository(session))
        return await service.count_for_user(user_id)
