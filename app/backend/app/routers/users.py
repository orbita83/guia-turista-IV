"""Rotas de cadastro e gestão da própria conta."""

from http import HTTPStatus
from typing import Annotated

from fastapi import APIRouter, HTTPException, Path, Response

from app.dependencies import (
    UNAUTHORIZED_HEADERS,
    CurrentAccount,
    UserServiceDep,
)
from app.models import User, UserKind
from app.schemas.users import (
    MAX_USER_ID,
    AccountCreate,
    AccountResponse,
    AccountUpdate,
)
from app.services.users import (
    AccountNotFoundError,
    EmailAlreadyRegisteredError,
)

router = APIRouter(prefix='/api/v1/usuarios', tags=['usuarios'])

type UserIdPath = Annotated[int, Path(ge=1, le=MAX_USER_ID)]

UNAUTHORIZED = {'description': 'Token ausente, inválido ou vencido'}
FORBIDDEN = {'description': 'A conta pertence a outro usuário'}
CONFLICT = {'description': 'E-mail já cadastrado'}


def _ensure_own_account(account: CurrentAccount, user_id: int) -> None:
    """Responde 403 antes de consultar o alvo (SE-07)."""
    if account.user.id != user_id:
        raise HTTPException(
            status_code=HTTPStatus.FORBIDDEN,
            detail='Você não tem permissão sobre esta conta.',
        )


def _account_gone() -> HTTPException:
    return HTTPException(
        status_code=HTTPStatus.UNAUTHORIZED,
        detail='Token inválido ou expirado.',
        headers=UNAUTHORIZED_HEADERS,
    )


@router.post(
    '/',
    status_code=HTTPStatus.CREATED,
    response_model=AccountResponse,
    summary='Cria uma conta',
    responses={HTTPStatus.CONFLICT: CONFLICT},
)
async def create_user(payload: AccountCreate, service: UserServiceDep) -> User:
    """Cadastra uma conta com e-mail e senha."""
    try:
        return await service.register(payload)
    except EmailAlreadyRegisteredError as exc:
        raise HTTPException(
            status_code=HTTPStatus.CONFLICT, detail='E-mail já cadastrado.'
        ) from exc


@router.get(
    '/me',
    response_model=AccountResponse,
    summary='Mostra a conta logada',
    responses={HTTPStatus.UNAUTHORIZED: UNAUTHORIZED},
)
async def read_me(account: CurrentAccount) -> User:
    """Devolve a conta dona do token."""
    return account.user


@router.get(
    '/{user_id}',
    response_model=AccountResponse,
    summary='Mostra a própria conta pelo id',
    responses={
        HTTPStatus.UNAUTHORIZED: UNAUTHORIZED,
        HTTPStatus.FORBIDDEN: FORBIDDEN,
    },
)
async def read_user(user_id: UserIdPath, account: CurrentAccount) -> User:
    """Devolve a própria conta pelo id."""
    _ensure_own_account(account, user_id)
    return account.user


@router.put(
    '/{user_id}',
    response_model=AccountResponse,
    summary='Altera a própria conta',
    responses={
        HTTPStatus.UNAUTHORIZED: UNAUTHORIZED,
        HTTPStatus.FORBIDDEN: FORBIDDEN,
        HTTPStatus.CONFLICT: CONFLICT,
    },
)
async def update_user(
    user_id: UserIdPath,
    payload: AccountUpdate,
    account: CurrentAccount,
    service: UserServiceDep,
) -> User:
    """Troca nome, e-mail e senha da própria conta."""
    _ensure_own_account(account, user_id)
    if account.user.kind is not UserKind.local:
        raise HTTPException(
            status_code=HTTPStatus.FORBIDDEN,
            detail='Apenas contas locais podem ser alteradas.',
        )
    try:
        return await service.update(user_id, payload)
    except EmailAlreadyRegisteredError as exc:
        raise HTTPException(
            status_code=HTTPStatus.CONFLICT, detail='E-mail já cadastrado.'
        ) from exc
    except AccountNotFoundError as exc:
        raise _account_gone() from exc


@router.delete(
    '/{user_id}',
    status_code=HTTPStatus.NO_CONTENT,
    summary='Remove a própria conta',
    responses={
        HTTPStatus.UNAUTHORIZED: UNAUTHORIZED,
        HTTPStatus.FORBIDDEN: FORBIDDEN,
    },
)
async def delete_user(
    user_id: UserIdPath, account: CurrentAccount, service: UserServiceDep
) -> Response:
    """Remove a própria conta e as viagens dela."""
    _ensure_own_account(account, user_id)
    try:
        await service.delete(user_id)
    except AccountNotFoundError as exc:
        raise _account_gone() from exc
    return Response(status_code=HTTPStatus.NO_CONTENT)
