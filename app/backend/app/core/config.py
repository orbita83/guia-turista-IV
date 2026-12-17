import json
import shutil
from functools import lru_cache
from pathlib import Path, PurePath
from typing import Literal

from pydantic import AliasChoices, Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


def find_repository_root(module_file: PurePath) -> Path:
    """Devolve a raiz do monorepo, ou a do backend quando isolado na imagem."""
    backend_root = Path(module_file.parents[2])
    if backend_root.name == 'backend' and backend_root.parent.name == 'app':
        return backend_root.parents[1]
    return backend_root


REPOSITORY_ROOT = find_repository_root(Path(__file__).resolve())
BACKEND_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=REPOSITORY_ROOT / '.env',
        env_file_encoding='utf-8',
        extra='ignore',
    )

    # Sem valor padrão: sem a chave a API não inicia (SE-02).
    secret_key: str = Field(min_length=32)
    algorithm: Literal['HS256'] = 'HS256'
    access_token_expire_minutes: int = Field(default=30, ge=1, le=1440)
    google_client_id: str = '776335673676-dk7od4ljhh43bio4bppf94i8ou0u9v9i.apps.googleusercontent.com'
    gemini_api_key: str = ''
    open_elevation_api_key: str = ''
    overpass_url: str = 'https://overpass-api.de/api/interpreter'
    gemini_timeout_seconds: float = Field(
        default=60.0,
        validation_alias=AliasChoices(
            'GEMINI_TIMEOUT_SECONDS', 'GEMINI_TIMEOUT_SEGUNDOS'
        ),
    )
    session_cookie_name: str = 'guia_turista_session'
    session_cookie_secure: bool = False
    session_cookie_samesite: Literal['lax', 'strict', 'none'] = 'lax'
    cors_origins: str = 'http://localhost:5173,http://localhost:3000'
    database_url: str = (
        'postgresql+psycopg://guia:guia@localhost:5433/guia_turista'
    )
    trips_file: Path = BACKEND_ROOT / 'static' / 'data' / 'viagens.json'
    legacy_trips_file: Path = (
        REPOSITORY_ROOT / 'static' / 'data' / 'viagens.json'
    )
    states_file: Path = (
        BACKEND_ROOT / 'static' / 'data' / 'estados_brasil.json'
    )

    def migrate_legacy_trips_file(self) -> None:
        """Copy the monolith history once, preserving its original file as backup."""
        if self.trips_file.exists() or not self.legacy_trips_file.exists():
            return
        try:
            data = json.loads(
                self.legacy_trips_file.read_text(encoding='utf-8')
            )
        except (OSError, ValueError) as exc:
            raise RuntimeError(
                'O arquivo legado de viagens não pôde ser lido.'
            ) from exc
        if not isinstance(data, dict) or not isinstance(
            data.get('usuarios', {}), dict
        ):
            raise TypeError(
                'O arquivo legado de viagens tem estrutura inválida.'
            )
        self.trips_file.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(self.legacy_trips_file, self.trips_file)

    @field_validator('database_url', mode='before')
    @classmethod
    def normalize_database_url(cls, value: object) -> str:
        """Normaliza o esquema da URL para o driver psycopg 3."""
        if not isinstance(value, str) or not value.strip():
            raise ValueError('DATABASE_URL não pode ser vazia.')
        url = value.strip()
        if url.startswith('postgres://'):
            return url.replace('postgres://', 'postgresql+psycopg://', 1)
        if url.startswith('postgresql://'):
            return url.replace('postgresql://', 'postgresql+psycopg://', 1)
        return url

    @field_validator('gemini_timeout_seconds', mode='before')
    @classmethod
    def preserve_legacy_timeout_fallback(cls, value: object) -> float:
        if isinstance(value, bool) or not isinstance(value, (int, float, str)):
            return 60.0
        try:
            timeout = float(value)
        except ValueError:
            return 60.0
        return timeout if 0 < timeout <= 120 else 60.0

    @property
    def states(self) -> dict[str, str]:
        try:
            data = json.loads(self.states_file.read_text(encoding='utf-8'))
        except OSError, ValueError:
            return {}
        return data if isinstance(data, dict) else {}

    @property
    def allowed_origins(self) -> list[str]:
        return [
            origin.strip()
            for origin in self.cors_origins.split(',')
            if origin.strip()
        ]


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]  # SECRET_KEY vem do ambiente
