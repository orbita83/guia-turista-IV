"""Schemas de cadastro, conta e token de acesso."""

from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    EmailStr,
    Field,
    SecretStr,
    field_validator,
)

MAX_USER_ID = 2_147_483_647


class AccountCreate(BaseModel):
    """Entrada de cadastro e de atualização da conta com e-mail e senha."""

    model_config = ConfigDict(
        extra='forbid',
        json_schema_extra={
            'examples': [
                {
                    'nome': 'Maria Souza',
                    'email': 'maria@example.com',
                    'senha': 'senha-forte-123',
                }
            ]
        },
    )

    nome: Annotated[str, Field(min_length=1, max_length=120)]
    email: Annotated[EmailStr, Field(max_length=254)]
    senha: Annotated[SecretStr, Field(min_length=8, max_length=128)]

    @field_validator('nome')
    @classmethod
    def strip_name(cls, value: str) -> str:
        """Remove espaços nas pontas e recusa nome só com espaços."""
        value = value.strip()
        if not value:
            raise ValueError('O nome não pode ficar vazio.')
        return value

    @field_validator('email')
    @classmethod
    def lowercase_email(cls, value: str) -> str:
        """Grava o e-mail em minúsculas, para não duplicar a conta."""
        return value.lower()


class AccountUpdate(AccountCreate):
    """Entrada da troca dos dados da conta (substitui nome, e-mail e senha)."""


class AccountResponse(BaseModel):
    """Conta publicada pela API, sem senha nem hash."""

    model_config = ConfigDict(
        from_attributes=True,
        json_schema_extra={
            'examples': [
                {
                    'id': '1',
                    'nome': 'Maria Souza',
                    'email': 'maria@example.com',
                    'tipo': 'local',
                }
            ]
        },
    )

    id: Annotated[str, BeforeValidator(str)]
    nome: Annotated[str, Field(validation_alias='name')]
    email: str | None
    tipo: Annotated[
        Literal['local', 'google', 'visitante'],
        Field(validation_alias='kind'),
    ]


class TokenResponse(BaseModel):
    """Token de acesso devolvido no login e na renovação."""

    model_config = ConfigDict(
        json_schema_extra={
            'examples': [
                {
                    'access_token': 'eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...',
                    'token_type': 'bearer',
                    'expires_in': 1800,
                }
            ]
        }
    )

    access_token: str
    token_type: Literal['bearer'] = 'bearer'
    expires_in: Annotated[int, Field(ge=0)]
