"""Schemas da sessão da SPA e dos logins com Google e visitante."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class User(BaseModel):
    """Usuário mostrado pela SPA."""

    id: str
    nome: str
    email: str = ''
    foto: str = ''
    tipo: Literal['local', 'google', 'visitante']


class GoogleLoginRequest(BaseModel):
    """Credencial JWT devolvida pelo botão do Google Identity Services."""

    model_config = ConfigDict(
        json_schema_extra={
            'examples': [{'credential': 'eyJhbGciOiJSUzI1NiIsImtpZCI6...'}]
        }
    )

    credential: str = Field(min_length=1)


class OperationalTelemetry(BaseModel):
    """Tempo no ar deste processo e total de roteiros salvos."""

    uptime_seconds: float = Field(ge=0)
    total_roteiros_persistidos: int = Field(ge=0)


class SessionResponse(BaseModel):
    """Sessão atual e parâmetros da SPA; `usuario` vem nulo sem login."""

    usuario: User | None
    google_client_id: str
    ufs: list[str]
    session_started_at: str | None = None
    session_duration_ms: float | None = None
    visitor_remaining_ms: float | None = None
    telemetria_operacional: OperationalTelemetry | None = None


class UserResponse(BaseModel):
    """Usuário logado e o início da sessão."""

    usuario: User
    session_started_at: str | None = None
    session_duration_ms: float | None = None
