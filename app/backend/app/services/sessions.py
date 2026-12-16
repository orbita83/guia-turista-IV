"""Regras de tempo da sessão do usuário, independentes do framework HTTP."""

import time
from collections.abc import MutableMapping
from datetime import UTC, datetime
from typing import Any

VISITOR_TTL_SECONDS = 2 * 60 * 60
SESSION_STARTED_AT = 'session_started_at'


def session_timing(session: MutableMapping[str, Any]) -> tuple[str, float]:
    """Devolve o início da sessão em ISO 8601 e a duração em milissegundos.

    Início ausente ou inválido é reiniciado agora e gravado na sessão.
    """
    now = time.time()
    try:
        started_at_f = float(session[SESSION_STARTED_AT])
    except KeyError, TypeError, ValueError:
        started_at_f = now
        session[SESSION_STARTED_AT] = started_at_f

    iso = datetime.fromtimestamp(started_at_f, tz=UTC).isoformat()
    duration_ms = max(0.0, round((now - started_at_f) * 1000, 2))
    return iso, duration_ms
