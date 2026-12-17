"""Testes de TripRepository contra PostgreSQL real."""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Trip
from app.repositories import TripRepository
from tests.factories import TripFactory, UserFactory


@pytest.mark.asyncio
async def test_lista_viagens_da_mais_recente_para_mais_antiga(
    db_session: AsyncSession,
) -> None:
    user = UserFactory.build()
    db_session.add(user)
    await db_session.flush()

    repo = TripRepository(db_session)
    older = repo.add(TripFactory.build(user_id=user.id, destination='Natal'))
    newer = repo.add(TripFactory.build(user_id=user.id, destination='Recife'))
    await db_session.flush()

    base_time = datetime(2026, 1, 10, 12, 0, tzinfo=UTC)
    await db_session.execute(
        update(Trip).where(Trip.id == older.id).values(created_at=base_time)
    )
    await db_session.execute(
        update(Trip)
        .where(Trip.id == newer.id)
        .values(created_at=base_time + timedelta(minutes=5))
    )
    await db_session.commit()

    trips = await repo.list_for_user(user.id)
    assert [trip.id for trip in trips] == [newer.id, older.id]


@pytest.mark.asyncio
async def test_isolamento_de_leitura_e_exclusao_por_usuario(
    db_session: AsyncSession,
) -> None:
    alice = UserFactory.build()
    bob = UserFactory.build()
    db_session.add_all([alice, bob])
    await db_session.flush()

    repo = TripRepository(db_session)
    alice_trip = repo.add(TripFactory.build(user_id=alice.id))
    await db_session.commit()

    assert await repo.get_for_user(bob.id, alice_trip.id) is None
    assert await repo.list_for_user(bob.id) == []
    assert await repo.delete_for_user(bob.id, alice_trip.id) is False
    await db_session.commit()

    assert await repo.get_for_user(alice.id, alice_trip.id) is not None
    assert await repo.delete_for_user(alice.id, alice_trip.id) is True
    await db_session.commit()
    assert await repo.get_for_user(alice.id, alice_trip.id) is None


@pytest.mark.asyncio
async def test_marcar_visita_duas_vezes_nao_duplica_nem_falha(
    db_session: AsyncSession,
) -> None:
    user = UserFactory.build()
    db_session.add(user)
    await db_session.flush()

    repo = TripRepository(db_session)
    trip = repo.add(TripFactory.build(user_id=user.id))
    await db_session.flush()

    await repo.mark_visited(trip.id, 'marco-zero')
    await repo.mark_visited(trip.id, 'marco-zero')
    await db_session.commit()

    assert await repo.list_visited_attraction_ids(trip.id) == ['marco-zero']
    assert await repo.list_visited_attraction_ids_for_trips([trip.id]) == {
        trip.id: ['marco-zero']
    }
    assert await repo.list_visited_attraction_ids_for_trips([]) == {}

    await repo.unmark_visited(trip.id, 'marco-zero')
    await repo.unmark_visited(trip.id, 'marco-zero')
    await db_session.commit()

    assert await repo.list_visited_attraction_ids(trip.id) == []


@pytest.mark.asyncio
async def test_contagem_de_persistidas_exclui_viagens_de_visitante(
    db_session: AsyncSession,
) -> None:
    local_user = UserFactory.build()
    google_user = UserFactory.build(google=True)
    visitor_user = UserFactory.build(visitante=True)
    db_session.add_all([local_user, google_user, visitor_user])
    await db_session.flush()

    repo = TripRepository(db_session)
    repo.add(TripFactory.build(user_id=local_user.id))
    repo.add(TripFactory.build(user_id=local_user.id))
    repo.add(TripFactory.build(user_id=google_user.id))
    repo.add(TripFactory.build(user_id=visitor_user.id))
    await db_session.commit()

    expected_local_count = 2
    expected_persisted_total = 3
    assert await repo.count_for_user(local_user.id) == expected_local_count
    assert await repo.count_for_user(visitor_user.id) == 1
    assert await repo.count_persisted() == expected_persisted_total
