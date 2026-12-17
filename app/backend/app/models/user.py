"""Model de contas de usuário."""

from datetime import datetime
from enum import StrEnum

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Identity,
    Index,
    String,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class UserKind(StrEnum):
    """Tipos de conta suportados pela aplicação."""

    local = 'local'
    google = 'google'
    visitante = 'visitante'


class User(Base):
    """Conta de usuário local, Google ou visitante temporário."""

    __tablename__ = 'users'
    __table_args__ = (
        CheckConstraint(
            '('
            "kind = 'local' "
            'AND email IS NOT NULL '
            'AND password_hash IS NOT NULL '
            'AND google_sub IS NULL '
            'AND expires_at IS NULL '
            'AND restores_user_id IS NULL'
            ') OR ('
            "kind = 'google' "
            'AND google_sub IS NOT NULL '
            'AND password_hash IS NULL '
            'AND expires_at IS NULL '
            'AND restores_user_id IS NULL'
            ') OR ('
            "kind = 'visitante' "
            'AND expires_at IS NOT NULL '
            'AND email IS NULL '
            'AND password_hash IS NULL '
            'AND google_sub IS NULL'
            ')',
            name='kind_credentials',
        ),
        Index('ix_users_expires_at', 'expires_at'),
    )

    id: Mapped[int] = mapped_column(Identity(), primary_key=True, init=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    kind: Mapped[UserKind] = mapped_column(
        Enum(
            UserKind,
            native_enum=False,
            create_constraint=True,
            length=16,
            values_callable=lambda enum_cls: [item.value for item in enum_cls],
        ),
        nullable=False,
    )
    email: Mapped[str | None] = mapped_column(
        String(254), unique=True, default=None
    )
    password_hash: Mapped[str | None] = mapped_column(
        String(255), default=None
    )
    google_sub: Mapped[str | None] = mapped_column(
        String(255), unique=True, default=None
    )
    picture_url: Mapped[str | None] = mapped_column(String(2048), default=None)
    expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), default=None
    )
    restores_user_id: Mapped[int | None] = mapped_column(
        ForeignKey('users.id', ondelete='SET NULL'), default=None
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), init=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        init=False,
    )
