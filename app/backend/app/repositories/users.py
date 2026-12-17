"""Consultas à tabela de usuários."""

from datetime import datetime

from sqlalchemy import CursorResult, delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import User, UserKind


class UserRepository:
    """Leitura e escrita de usuários. Não faz commit (DB-09)."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get_by_id(self, user_id: int) -> User | None:
        """Busca o usuário pelo id."""
        return await self._session.get(User, user_id)

    async def get_by_id_for_update(self, user_id: int) -> User | None:
        """Busca o usuário travando a linha, com os dados atuais do banco."""
        result = await self._session.execute(
            select(User)
            .where(User.id == user_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        return result.scalar_one_or_none()

    async def get_by_email(self, email: str) -> User | None:
        """Busca o usuário pelo e-mail já em minúsculas."""
        result = await self._session.execute(
            select(User).where(User.email == email)
        )
        return result.scalar_one_or_none()

    async def get_by_google_sub(self, google_sub: str) -> User | None:
        """Busca a conta Google pelo identificador imutável `google_sub`."""
        result = await self._session.execute(
            select(User).where(User.google_sub == google_sub)
        )
        return result.scalar_one_or_none()

    async def delete_expired_visitors(self, now: datetime) -> int:
        """Remove visitantes vencidos; suas viagens saem por cascata."""
        result = await self._session.execute(
            delete(User).where(
                User.kind == UserKind.visitante,
                User.expires_at.is_not(None),
                User.expires_at <= now,
            )
        )
        if isinstance(result, CursorResult):
            return int(result.rowcount or 0)
        return 0

    def add(self, user: User) -> None:
        """Marca o usuário novo para inserção."""
        self._session.add(user)

    async def remove(self, user: User) -> None:
        """Marca o usuário para remoção; viagens saem por cascata."""
        await self._session.delete(user)
