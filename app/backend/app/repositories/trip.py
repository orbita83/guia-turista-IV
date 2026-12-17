"""Repositório de viagens e atrativos visitados no PostgreSQL."""

from collections.abc import Sequence
from uuid import UUID

from sqlalchemy import CursorResult, delete, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Trip, User, UserKind, VisitedAttraction


class TripRepository:
    """Encapsula consultas e escritas de viagens filtradas por usuário."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def list_for_user(
        self, user_id: int, *, offset: int = 0, limit: int | None = None
    ) -> list[Trip]:
        """Lista viagens do usuário da mais recente para a mais antiga."""
        stmt = (
            select(Trip)
            .where(Trip.user_id == user_id)
            .order_by(Trip.created_at.desc(), Trip.id.desc())
            .offset(offset)
            .limit(limit)
        )
        result = await self._session.scalars(stmt)
        return list(result.all())

    async def get_for_user(self, user_id: int, trip_id: UUID) -> Trip | None:
        """Busca uma viagem específica garantindo o filtro por usuário."""
        stmt = select(Trip).where(
            Trip.user_id == user_id,
            Trip.id == trip_id,
        )
        return await self._session.scalar(stmt)

    def add(self, trip: Trip) -> Trip:
        """Registra uma nova viagem na sessão atual sem efetivar commit."""
        self._session.add(trip)
        return trip

    async def delete_for_user(self, user_id: int, trip_id: UUID) -> bool:
        """Remove uma viagem do usuário de forma atômica."""
        stmt = delete(Trip).where(
            Trip.user_id == user_id,
            Trip.id == trip_id,
        )
        result = await self._session.execute(stmt)
        return isinstance(result, CursorResult) and (result.rowcount or 0) > 0

    async def list_visited_attraction_ids(self, trip_id: UUID) -> list[str]:
        """Retorna os IDs de atrativos visitados em ordem de marcação."""
        stmt = (
            select(VisitedAttraction.attraction_id)
            .where(VisitedAttraction.trip_id == trip_id)
            .order_by(
                VisitedAttraction.visited_at.asc(),
                VisitedAttraction.attraction_id.asc(),
            )
        )
        result = await self._session.scalars(stmt)
        return list(result.all())

    async def list_visited_attraction_ids_for_trips(
        self, trip_ids: Sequence[UUID]
    ) -> dict[UUID, list[str]]:
        """Carrega em lote os atrativos visitados de várias viagens."""
        if not trip_ids:
            return {}
        stmt = (
            select(VisitedAttraction.trip_id, VisitedAttraction.attraction_id)
            .where(VisitedAttraction.trip_id.in_(trip_ids))
            .order_by(
                VisitedAttraction.visited_at.asc(),
                VisitedAttraction.attraction_id.asc(),
            )
        )
        rows = (await self._session.execute(stmt)).all()
        visited_by_trip: dict[UUID, list[str]] = {
            trip_id: [] for trip_id in trip_ids
        }
        for trip_id, attraction_id in rows:
            visited_by_trip[trip_id].append(attraction_id)
        return visited_by_trip

    async def mark_visited(self, trip_id: UUID, attraction_id: str) -> None:
        """Marca um atrativo como visitado de forma idempotente."""
        stmt = (
            pg_insert(VisitedAttraction)
            .values(trip_id=trip_id, attraction_id=attraction_id)
            .on_conflict_do_nothing(
                index_elements=[
                    VisitedAttraction.trip_id,
                    VisitedAttraction.attraction_id,
                ]
            )
        )
        await self._session.execute(stmt)

    async def unmark_visited(self, trip_id: UUID, attraction_id: str) -> None:
        """Remove a marcação de visita de um atrativo da viagem."""
        stmt = delete(VisitedAttraction).where(
            VisitedAttraction.trip_id == trip_id,
            VisitedAttraction.attraction_id == attraction_id,
        )
        await self._session.execute(stmt)

    async def count_for_user(self, user_id: int) -> int:
        """Conta quantas viagens pertencem ao usuário informado."""
        stmt = select(func.count(Trip.id)).where(Trip.user_id == user_id)
        return int(await self._session.scalar(stmt) or 0)

    async def count_persisted(self) -> int:
        """Conta viagens persistidas globalmente, excluindo visitantes."""
        stmt = (
            select(func.count(Trip.id))
            .join(User, Trip.user_id == User.id)
            .where(User.kind != UserKind.visitante)
        )
        return int(await self._session.scalar(stmt) or 0)
