"""Indicadores operacionais agregados sem expor informações de usuários."""

from time import monotonic


def operational_snapshot(
    total_persisted: int,
    started_at: float,
    *,
    active_http_requests: int | None = None,
) -> dict[str, int | float]:
    """Uptime do processo atual e quantidade de roteiros persistidos.

    O total vem do banco e exclui as viagens temporárias de visitantes.
    """
    snapshot: dict[str, int | float] = {
        'uptime_seconds': round(max(0.0, monotonic() - started_at), 3),
        'total_roteiros_persistidos': total_persisted,
    }
    if active_http_requests is not None:
        snapshot['requisicoes_http_ativas'] = active_http_requests
    return snapshot
