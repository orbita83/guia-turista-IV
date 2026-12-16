import pytest

from app.core.config import Settings


def test_session_secret_fallback_is_random_and_not_a_known_default(
    monkeypatch,
) -> None:
    monkeypatch.delenv('SECRET_KEY', raising=False)
    first = Settings(_env_file=None).secret_key  # type: ignore[call-arg]
    second = Settings(_env_file=None).secret_key  # type: ignore[call-arg]
    assert len(first) >= 32
    assert first != second
    assert first != 'guia-turista-secret-key-2026-python'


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
