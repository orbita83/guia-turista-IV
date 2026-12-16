"""Tempo de sessão compartilhado por autenticação e streaming."""

from typing import Any

import pytest
from freezegun import freeze_time

from app.services.sessions import SESSION_STARTED_AT, session_timing

NOW = '2026-12-16T12:00:00+00:00'
NOW_TIMESTAMP = 1_797_422_400.0
ELAPSED_SECONDS = 2.5


@freeze_time(NOW)
def test_tempo_de_sessao_mede_duracao_desde_o_inicio_gravado() -> None:
    session: dict[str, Any] = {
        SESSION_STARTED_AT: NOW_TIMESTAMP - ELAPSED_SECONDS
    }

    started_at, duration_ms = session_timing(session)

    assert started_at == '2026-12-16T11:59:57.500000+00:00'
    assert duration_ms == ELAPSED_SECONDS * 1000
    assert session[SESSION_STARTED_AT] == NOW_TIMESTAMP - ELAPSED_SECONDS


@freeze_time(NOW)
@pytest.mark.parametrize(
    'session',
    [{}, {SESSION_STARTED_AT: None}, {SESSION_STARTED_AT: 'invalido'}],
    ids=['ausente', 'nulo', 'invalido'],
)
def test_tempo_de_sessao_sem_inicio_valido_reinicia_agora(
    session: dict[str, Any],
) -> None:
    started_at, duration_ms = session_timing(session)

    assert started_at == NOW
    assert duration_ms == 0.0
    assert session[SESSION_STARTED_AT] == NOW_TIMESTAMP


@freeze_time(NOW)
def test_tempo_de_sessao_com_inicio_no_futuro_nao_fica_negativo() -> None:
    session: dict[str, Any] = {SESSION_STARTED_AT: NOW_TIMESTAMP + 10}

    _, duration_ms = session_timing(session)

    assert duration_ms == 0.0
