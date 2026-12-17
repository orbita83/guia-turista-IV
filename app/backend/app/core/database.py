"""Criação da engine assíncrona e da fábrica de sessões do PostgreSQL."""

from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)


def create_engine(database_url: str) -> AsyncEngine:
    """Cria a engine assíncrona compatível com pools gerenciados."""
    return create_async_engine(
        database_url,
        connect_args={'prepare_threshold': None},
    )


def create_session_factory(
    engine: AsyncEngine,
) -> async_sessionmaker[AsyncSession]:
    """Cria a fábrica de sessões assíncronas sem expiração no commit."""
    return async_sessionmaker(engine, expire_on_commit=False)
