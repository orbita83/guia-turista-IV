"""Testes de integridade dos models SQLAlchemy contra PostgreSQL real."""

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Trip, User, UserKind, VisitedAttraction
from tests.factories import TripFactory, UserFactory, VisitedAttractionFactory


@pytest.mark.asyncio
async def test_persiste_usuario_local_google_e_visitante(
    db_session: AsyncSession,
) -> None:
    local_user = UserFactory.build()
    google_user = UserFactory.build(google=True)
    visitor_user = UserFactory.build(visitante=True)

    db_session.add_all([local_user, google_user, visitor_user])
    await db_session.commit()

    assert local_user.id is not None
    assert google_user.id is not None
    assert visitor_user.id is not None
    assert local_user.created_at is not None
    assert local_user.updated_at is not None


@pytest.mark.asyncio
async def test_email_duplicado_lanca_integrity_error(
    db_session: AsyncSession,
) -> None:
    first = UserFactory.build(email='duplicado@example.com')
    second = UserFactory.build(email='duplicado@example.com')
    db_session.add_all([first, second])

    with pytest.raises(IntegrityError):
        await db_session.commit()
    await db_session.rollback()


@pytest.mark.asyncio
async def test_google_sub_duplicado_lanca_integrity_error(
    db_session: AsyncSession,
) -> None:
    first = UserFactory.build(google=True, google_sub='sub-unico')
    second = UserFactory.build(google=True, google_sub='sub-unico')
    db_session.add_all([first, second])

    with pytest.raises(IntegrityError):
        await db_session.commit()
    await db_session.rollback()


@pytest.mark.asyncio
async def test_permite_multiplos_visitantes_sem_email(
    db_session: AsyncSession,
) -> None:
    first = UserFactory.build(visitante=True)
    second = UserFactory.build(visitante=True)
    db_session.add_all([first, second])
    await db_session.commit()

    result = await db_session.scalars(
        select(User).where(User.kind == UserKind.visitante)
    )
    assert {user.id for user in result.all()} == {first.id, second.id}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    'overrides',
    [
        {'kind': UserKind.local, 'email': None},
        {'kind': UserKind.local, 'password_hash': None},
        {'kind': UserKind.local, 'google_sub': 'sub-indevido'},
        {
            'kind': UserKind.local,
            'expires_at': datetime.now(UTC) + timedelta(hours=1),
        },
        {
            'kind': UserKind.google,
            'email': 'google@example.com',
            'password_hash': 'hash-indevido',
            'google_sub': 'sub-1',
        },
        {
            'kind': UserKind.google,
            'email': 'google@example.com',
            'password_hash': None,
            'google_sub': None,
        },
        {
            'kind': UserKind.visitante,
            'email': None,
            'password_hash': None,
            'google_sub': None,
            'expires_at': None,
        },
        {
            'kind': UserKind.visitante,
            'email': 'visitor@example.com',
            'password_hash': None,
            'google_sub': None,
            'expires_at': datetime.now(UTC) + timedelta(hours=1),
        },
        {
            'kind': UserKind.visitante,
            'email': None,
            'password_hash': 'hash-indevido',
            'google_sub': None,
            'expires_at': datetime.now(UTC) + timedelta(hours=1),
        },
    ],
)
async def test_check_constraint_credenciais_rejeita_combinacao_invalida(
    db_session: AsyncSession, overrides: dict[str, Any]
) -> None:
    user = UserFactory.build(**overrides)
    db_session.add(user)

    with pytest.raises(IntegrityError):
        await db_session.commit()
    await db_session.rollback()


@pytest.mark.asyncio
async def test_trip_exige_usuario_existente(db_session: AsyncSession) -> None:
    trip = TripFactory.build(user_id=999999)
    db_session.add(trip)

    with pytest.raises(IntegrityError):
        await db_session.commit()
    await db_session.rollback()


@pytest.mark.asyncio
async def test_visited_attraction_exige_trip_existente(
    db_session: AsyncSession,
) -> None:
    trip = TripFactory.build(user_id=1)
    visit = VisitedAttractionFactory.build(trip_id=trip.id)
    db_session.add(visit)

    with pytest.raises(IntegrityError):
        await db_session.commit()
    await db_session.rollback()


@pytest.mark.asyncio
async def test_visited_attraction_rejeita_chave_composta_duplicada(
    db_session: AsyncSession,
) -> None:
    user = UserFactory.build()
    db_session.add(user)
    await db_session.flush()

    trip = TripFactory.build(user_id=user.id)
    db_session.add(trip)
    await db_session.flush()

    first = VisitedAttraction(trip_id=trip.id, attraction_id='marco-zero')
    second = VisitedAttraction(trip_id=trip.id, attraction_id='marco-zero')
    db_session.add_all([first, second])

    with pytest.raises(IntegrityError):
        await db_session.commit()
    await db_session.rollback()


@pytest.mark.asyncio
async def test_exclusao_usuario_remove_viagens_e_visitas_em_cascata(
    db_session: AsyncSession,
) -> None:
    user = UserFactory.build()
    db_session.add(user)
    await db_session.flush()

    trip = TripFactory.build(user_id=user.id)
    db_session.add(trip)
    await db_session.flush()

    visit = VisitedAttractionFactory.build(trip_id=trip.id)
    db_session.add(visit)
    await db_session.commit()

    await db_session.delete(user)
    await db_session.commit()

    trips_left = (await db_session.scalars(select(Trip))).all()
    visits_left = (await db_session.scalars(select(VisitedAttraction))).all()
    assert trips_left == []
    assert visits_left == []


@pytest.mark.asyncio
async def test_exclusao_usuario_google_define_restores_user_id_como_nulo(
    db_session: AsyncSession,
) -> None:
    google_user = UserFactory.build(google=True)
    db_session.add(google_user)
    await db_session.flush()

    visitor = UserFactory.build(
        visitante=True, restores_user_id=google_user.id
    )
    db_session.add(visitor)
    await db_session.commit()

    await db_session.delete(google_user)
    await db_session.commit()
    await db_session.refresh(visitor)

    assert visitor.restores_user_id is None
