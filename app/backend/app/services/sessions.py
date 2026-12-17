"""Regras de tempo e chaves de sessão independentes do framework HTTP."""

from datetime import UTC, datetime

from app.models import UserKind

VISITOR_TTL_SECONDS = 2 * 60 * 60


def session_timing(
    auth_time: datetime, *, now: datetime | None = None
) -> tuple[str, float]:
    """Devolve o início da sessão em ISO 8601 e a duração em milissegundos."""
    current = now or datetime.now(UTC)
    started = (
        auth_time.astimezone(UTC)
        if auth_time.tzinfo is not None
        else auth_time.replace(tzinfo=UTC)
    )
    iso = started.isoformat()
    duration_ms = max(
        0.0, round((current - started).total_seconds() * 1000, 2)
    )
    return iso, duration_ms


def visitor_remaining_ms(
    expires_at: datetime | None, *, now: datetime | None = None
) -> float | None:
    """Calcula o tempo restante da sessão visitante em milissegundos."""
    if expires_at is None:
        return None
    current = now or datetime.now(UTC)
    target = (
        expires_at.astimezone(UTC)
        if expires_at.tzinfo is not None
        else expires_at.replace(tzinfo=UTC)
    )
    return max(0.0, round((target - current).total_seconds() * 1000, 2))


def storage_user_key(user_id: int, kind: UserKind | str) -> str:
    """Monta a chave temporária do usuário para o TripStorage legado."""
    if kind == UserKind.visitante:
        return f'visitante_{user_id}'
    return str(user_id)
