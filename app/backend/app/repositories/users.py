"""Consultas à tabela de usuários."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import User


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

    def add(self, user: User) -> None:
        """Marca o usuário novo para inserção."""
        self._session.add(user)

    async def remove(self, user: User) -> None:
        """Marca o usuário para remoção; viagens saem por cascata."""
        await self._session.delete(user)
