from pathlib import PurePosixPath

import pytest
from pydantic import ValidationError

from app.core.config import Settings, find_repository_root


def test_api_nao_inicia_sem_secret_key(monkeypatch) -> None:
    monkeypatch.delenv('SECRET_KEY', raising=False)
    with pytest.raises(ValidationError, match='secret_key'):
        Settings(_env_file=None)  # type: ignore[call-arg]


def test_secret_key_com_menos_de_32_caracteres_e_recusada(
    monkeypatch,
) -> None:
    monkeypatch.setenv('SECRET_KEY', 'curta')
    with pytest.raises(ValidationError, match='secret_key'):
        Settings(_env_file=None)  # type: ignore[call-arg]


def test_session_secret_can_be_configured_from_environment(
    monkeypatch,
) -> None:
    monkeypatch.setenv(
        'SECRET_KEY', 'configured-test-secret-that-is-long-enough'
    )
    assert (
        Settings(_env_file=None).secret_key  # type: ignore[call-arg]  # parâmetro do pydantic-settings
        == 'configured-test-secret-that-is-long-enough'
    )


@pytest.mark.parametrize(
    ('raw_url', 'expected_url'),
    [
        (
            'postgres://user:pass@db.example.com:5432/app',
            'postgresql+psycopg://user:pass@db.example.com:5432/app',
        ),
        (
            'postgresql://user:pass@db.example.com:5432/app',
            'postgresql+psycopg://user:pass@db.example.com:5432/app',
        ),
        (
            'postgresql+psycopg://user:pass@db.example.com:5432/app',
            'postgresql+psycopg://user:pass@db.example.com:5432/app',
        ),
    ],
)
def test_database_url_normalizes_scheme_to_psycopg(
    monkeypatch: pytest.MonkeyPatch, raw_url: str, expected_url: str
) -> None:
    monkeypatch.setenv('DATABASE_URL', raw_url)
    settings = Settings(_env_file=None)  # type: ignore[call-arg]
    assert settings.database_url == expected_url


def test_database_url_rejects_empty_value(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv('DATABASE_URL', '   ')
    with pytest.raises(ValueError, match='DATABASE_URL'):
        Settings(_env_file=None)  # type: ignore[call-arg]


@pytest.mark.parametrize(
    ('module_file', 'expected_root'),
    [
        (
            '/repo/app/backend/app/core/config.py',
            '/repo',
        ),
        ('/app/app/core/config.py', '/app'),
    ],
)
def test_find_repository_root_resolve_monorepo_e_imagem(
    module_file: str, expected_root: str
) -> None:
    root = find_repository_root(PurePosixPath(module_file))

    assert root.as_posix() == expected_root
