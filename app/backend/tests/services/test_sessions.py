"""Tempo de sessão e chaves compartilhadas por autenticação e streaming."""

from datetime import UTC, datetime, timedelta, timezone

from freezegun import freeze_time

from app.services.sessions import session_timing, visitor_remaining_ms

NOW = '2026-12-16T12:00:00+00:00'
NOW_DT = datetime(2026, 12, 16, 12, 0, 0, tzinfo=UTC)
ELAPSED_SECONDS = 2.5
REMAINING_SECONDS = 5


@freeze_time(NOW)
def test_tempo_de_sessao_mede_duracao_desde_auth_time() -> None:
    auth_time = NOW_DT - timedelta(seconds=ELAPSED_SECONDS)

    started_at, duration_ms = session_timing(auth_time)

    assert started_at == '2026-12-16T11:59:57.500000+00:00'
    assert duration_ms == ELAPSED_SECONDS * 1000


def test_tempo_de_sessao_normaliza_fuso_e_nao_fica_negativo() -> None:
    brt = timezone(timedelta(hours=-3))
    auth_time = datetime(2026, 12, 16, 9, 0, 10, tzinfo=brt)

    started_at, duration_ms = session_timing(auth_time, now=NOW_DT)

    assert started_at == '2026-12-16T12:00:10+00:00'
    assert duration_ms == 0.0


def test_tempo_restante_visitante_calcula_e_limita_em_zero() -> None:
    assert visitor_remaining_ms(None, now=NOW_DT) is None
    assert (
        visitor_remaining_ms(
            NOW_DT + timedelta(seconds=REMAINING_SECONDS), now=NOW_DT
        )
        == REMAINING_SECONDS * 1000
    )
    assert (
        visitor_remaining_ms(NOW_DT - timedelta(seconds=1), now=NOW_DT) == 0.0
    )
