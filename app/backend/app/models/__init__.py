"""Models SQLAlchemy da aplicação."""

from app.models.base import Base
from app.models.trip import Trip, VisitedAttraction
from app.models.user import User, UserKind

__all__ = ['Base', 'Trip', 'User', 'UserKind', 'VisitedAttraction']
