"""Models de viagens planejadas e atrativos visitados."""

from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import DateTime, ForeignKey, Index, String, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class Trip(Base):
    """Roteiro de viagem persistido para um usuário."""

    __tablename__ = 'trips'
    __table_args__ = (
        Index('ix_trips_user_id_created_at', 'user_id', 'created_at'),
    )

    user_id: Mapped[int] = mapped_column(
        ForeignKey('users.id', ondelete='CASCADE'), nullable=False
    )
    origin: Mapped[str] = mapped_column(String(120), nullable=False)
    destination: Mapped[str] = mapped_column(String(120), nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), primary_key=True, default_factory=uuid4
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), init=False
    )


class VisitedAttraction(Base):
    """Registro de atrativo marcado como visitado em uma viagem."""

    __tablename__ = 'visited_attractions'

    trip_id: Mapped[UUID] = mapped_column(
        ForeignKey('trips.id', ondelete='CASCADE'), primary_key=True
    )
    attraction_id: Mapped[str] = mapped_column(String(200), primary_key=True)
    visited_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), init=False
    )
