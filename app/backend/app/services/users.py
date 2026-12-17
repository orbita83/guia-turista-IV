"""Regras de cadastro, atualização e remoção da conta local."""

from anyio.to_thread import run_sync
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import hash_password
from app.models import User, UserKind
from app.repositories.users import UserRepository
from app.schemas.users import AccountCreate, AccountUpdate


class EmailAlreadyRegisteredError(Exception):
    """O e-mail já pertence a outra conta."""


class AccountNotFoundError(Exception):
    """A conta não existe mais."""


class UserService:
    """Operações de negócio sobre contas com e-mail e senha."""

    def __init__(self, session: AsyncSession, users: UserRepository) -> None:
        self._session = session
        self._users = users

    async def register(self, payload: AccountCreate) -> User:
        """Cria uma conta local, gravando só o hash da senha."""
        password_hash = await run_sync(
            hash_password, payload.senha.get_secret_value()
        )
        user = User(
            name=payload.nome,
            kind=UserKind.local,
            email=payload.email,
            password_hash=password_hash,
        )
        self._users.add(user)
        await self._commit_unique(user)
        return user

    async def update(self, user_id: int, payload: AccountUpdate) -> User:
        """Troca nome, e-mail e senha da conta."""
        # O hash sai antes de travar a linha: a trava não espera o Argon2.
        password_hash = await run_sync(
            hash_password, payload.senha.get_secret_value()
        )
        user = await self._users.get_by_id_for_update(user_id)
        if user is None:
            raise AccountNotFoundError
        user.name = payload.nome
        user.email = payload.email
        user.password_hash = password_hash
        await self._commit_unique(user)
        return user

    async def delete(self, user_id: int) -> None:
        """Remove a conta e, por cascata, as viagens dela."""
        user = await self._users.get_by_id_for_update(user_id)
        if user is None:
            raise AccountNotFoundError
        await self._users.remove(user)
        await self._session.commit()

    async def _commit_unique(self, user: User) -> None:
        try:
            await self._session.commit()
        except IntegrityError as exc:
            await self._session.rollback()
            raise EmailAlreadyRegisteredError from exc
