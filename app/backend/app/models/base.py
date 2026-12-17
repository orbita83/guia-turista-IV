"""Base declarativa e convenção de nomes do banco de dados."""

from sqlalchemy import MetaData
from sqlalchemy.orm import DeclarativeBase, MappedAsDataclass

NAMING_CONVENTION: dict[str, str] = {
    'ix': 'ix_%(column_0_label)s',
    'uq': 'uq_%(table_name)s_%(column_0_name)s',
    'ck': 'ck_%(table_name)s_%(constraint_name)s',
    'fk': 'fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s',
    'pk': 'pk_%(table_name)s',
}


class Base(MappedAsDataclass, DeclarativeBase):
    """Classe base para todos os models SQLAlchemy da aplicação."""

    metadata = MetaData(naming_convention=NAMING_CONVENTION)
