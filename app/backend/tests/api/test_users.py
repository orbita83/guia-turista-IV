"""Testes das rotas de cadastro e gestão da conta."""

import httpx
import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import verify_password
from app.models import User
from tests.conftest import TEST_PASSWORD, access_token_for, bearer

TWO_USERS = 2
NEW_USER = {
    'nome': 'Maria Souza',
    'email': 'Maria@Example.com',
    'senha': 'senha-nova-123',
}


async def _count_users(session: AsyncSession) -> int:
    return await session.scalar(select(func.count()).select_from(User)) or 0


@pytest.mark.asyncio
async def test_cadastro_retorna_201_sem_senha_nem_hash(
    api: httpx.AsyncClient,
) -> None:
    response = await api.post('/api/v1/usuarios/', json=NEW_USER)

    assert response.status_code == httpx.codes.CREATED
    body = response.json()
    assert body == {
        'id': body['id'],
        'nome': 'Maria Souza',
        'email': 'maria@example.com',
        'tipo': 'local',
    }
    assert 'senha-nova-123' not in response.text
    assert 'argon2' not in response.text


@pytest.mark.asyncio
async def test_cadastro_grava_so_o_hash_argon2(
    api: httpx.AsyncClient, db_session: AsyncSession
) -> None:
    await api.post('/api/v1/usuarios/', json=NEW_USER)

    user = await db_session.scalar(select(User))
    assert user is not None
    assert user.email == 'maria@example.com'
    assert user.password_hash is not None
    assert user.password_hash.startswith('$argon2')
    assert user.password_hash != 'senha-nova-123'
    assert verify_password('senha-nova-123', user.password_hash)


@pytest.mark.asyncio
async def test_cadastro_com_email_repetido_retorna_409_sem_duplicar(
    api: httpx.AsyncClient, db_session: AsyncSession
) -> None:
    await api.post('/api/v1/usuarios/', json=NEW_USER)

    response = await api.post(
        '/api/v1/usuarios/', json={**NEW_USER, 'email': 'MARIA@example.com'}
    )

    assert response.status_code == httpx.codes.CONFLICT
    assert response.json() == {'detail': 'E-mail já cadastrado.'}
    assert await _count_users(db_session) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize(
    'change',
    [
        {'senha': 'curta12'},
        {'senha': 'x' * 129},
        {'email': 'sem-arroba'},
        {'email': 'a' * 250 + '@example.com'},
        {'nome': '   '},
        {'nome': 'n' * 121},
        {'tipo': 'google'},
    ],
)
async def test_cadastro_invalido_retorna_422(
    api: httpx.AsyncClient, change: dict[str, str]
) -> None:
    response = await api.post('/api/v1/usuarios/', json={**NEW_USER, **change})

    assert response.status_code == httpx.codes.UNPROCESSABLE_ENTITY


@pytest.mark.asyncio
async def test_cadastro_aceita_senha_de_8_e_de_128_caracteres(
    api: httpx.AsyncClient,
) -> None:
    short = await api.post(
        '/api/v1/usuarios/',
        json={**NEW_USER, 'email': 'a@example.com', 'senha': '8' * 8},
    )
    long = await api.post(
        '/api/v1/usuarios/',
        json={**NEW_USER, 'email': 'b@example.com', 'senha': '9' * 128},
    )

    assert short.status_code == httpx.codes.CREATED
    assert long.status_code == httpx.codes.CREATED


@pytest.mark.asyncio
async def test_me_retorna_a_conta_do_bearer(
    api: httpx.AsyncClient, local_user: User
) -> None:
    response = await api.get(
        '/api/v1/usuarios/me',
        headers=bearer(access_token_for(local_user.id)),
    )

    assert response.status_code == httpx.codes.OK
    assert response.json() == {
        'id': str(local_user.id),
        'nome': local_user.name,
        'email': local_user.email,
        'tipo': 'local',
    }


@pytest.mark.asyncio
async def test_me_aceita_o_token_pelo_cookie(
    api: httpx.AsyncClient, local_user: User
) -> None:
    api.cookies.set(
        'guia_access_token', access_token_for(local_user.id), path='/api/v1'
    )

    response = await api.get('/api/v1/usuarios/me')

    assert response.status_code == httpx.codes.OK
    assert response.json()['id'] == str(local_user.id)


@pytest.mark.asyncio
async def test_bearer_tem_prioridade_sobre_o_cookie(
    api: httpx.AsyncClient, local_user: User, other_user: User
) -> None:
    api.cookies.set(
        'guia_access_token', access_token_for(local_user.id), path='/api/v1'
    )

    response = await api.get(
        '/api/v1/usuarios/me',
        headers=bearer(access_token_for(other_user.id)),
    )

    assert response.json()['id'] == str(other_user.id)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ('method', 'path'),
    [
        ('GET', '/api/v1/usuarios/me'),
        ('GET', '/api/v1/usuarios/1'),
        ('PUT', '/api/v1/usuarios/1'),
        ('DELETE', '/api/v1/usuarios/1'),
    ],
)
async def test_rota_protegida_sem_token_retorna_401_com_www_authenticate(
    api: httpx.AsyncClient, method: str, path: str
) -> None:
    response = await api.request(method, path, json=NEW_USER)

    assert response.status_code == httpx.codes.UNAUTHORIZED
    assert response.headers['www-authenticate'] == 'Bearer'
    assert response.json() == {'detail': 'Autenticação necessária.'}


@pytest.mark.asyncio
async def test_token_adulterado_retorna_401(
    api: httpx.AsyncClient, local_user: User
) -> None:
    token = access_token_for(local_user.id)

    response = await api.get(
        '/api/v1/usuarios/me', headers=bearer(token[:-3] + 'abc')
    )

    assert response.status_code == httpx.codes.UNAUTHORIZED
    assert response.headers['www-authenticate'] == 'Bearer'


@pytest.mark.asyncio
async def test_token_de_conta_removida_retorna_401(
    api: httpx.AsyncClient, local_user: User, db_session: AsyncSession
) -> None:
    token = access_token_for(local_user.id)
    await db_session.delete(await db_session.get(User, local_user.id))
    await db_session.commit()

    response = await api.get('/api/v1/usuarios/me', headers=bearer(token))

    assert response.status_code == httpx.codes.UNAUTHORIZED
    assert response.headers['www-authenticate'] == 'Bearer'


@pytest.mark.asyncio
async def test_buscar_a_propria_conta_por_id_retorna_200(
    api: httpx.AsyncClient, local_user: User
) -> None:
    response = await api.get(
        f'/api/v1/usuarios/{local_user.id}',
        headers=bearer(access_token_for(local_user.id)),
    )

    assert response.status_code == httpx.codes.OK
    assert response.json()['id'] == str(local_user.id)


@pytest.mark.asyncio
@pytest.mark.parametrize('method', ['GET', 'PUT', 'DELETE'])
async def test_conta_de_outro_usuario_retorna_403(
    api: httpx.AsyncClient,
    local_user: User,
    other_user: User,
    db_session: AsyncSession,
    method: str,
) -> None:
    response = await api.request(
        method,
        f'/api/v1/usuarios/{other_user.id}',
        headers=bearer(access_token_for(local_user.id)),
        json=NEW_USER,
    )

    assert response.status_code == httpx.codes.FORBIDDEN
    assert await _count_users(db_session) == TWO_USERS
    await db_session.refresh(other_user)
    assert other_user.name != NEW_USER['nome']


@pytest.mark.asyncio
@pytest.mark.parametrize('user_id', ['0', '-1', 'abc', '2147483648'])
async def test_id_invalido_no_caminho_retorna_422(
    api: httpx.AsyncClient, local_user: User, user_id: str
) -> None:
    response = await api.get(
        f'/api/v1/usuarios/{user_id}',
        headers=bearer(access_token_for(local_user.id)),
    )

    assert response.status_code == httpx.codes.UNPROCESSABLE_ENTITY


@pytest.mark.asyncio
async def test_atualizar_troca_dados_e_grava_novo_hash(
    api: httpx.AsyncClient, local_user: User, db_session: AsyncSession
) -> None:
    old_hash = local_user.password_hash

    response = await api.put(
        f'/api/v1/usuarios/{local_user.id}',
        headers=bearer(access_token_for(local_user.id)),
        json=NEW_USER,
    )

    assert response.status_code == httpx.codes.OK
    assert response.json() == {
        'id': str(local_user.id),
        'nome': 'Maria Souza',
        'email': 'maria@example.com',
        'tipo': 'local',
    }
    await db_session.refresh(local_user)
    new_hash = local_user.password_hash
    assert new_hash is not None
    assert new_hash != old_hash
    assert new_hash.startswith('$argon2')
    assert verify_password('senha-nova-123', new_hash)
    assert not verify_password(TEST_PASSWORD, new_hash)


@pytest.mark.asyncio
async def test_atualizar_com_email_de_outra_conta_retorna_409(
    api: httpx.AsyncClient,
    local_user: User,
    other_user: User,
    db_session: AsyncSession,
) -> None:
    old_email = local_user.email

    response = await api.put(
        f'/api/v1/usuarios/{local_user.id}',
        headers=bearer(access_token_for(local_user.id)),
        json={**NEW_USER, 'email': other_user.email},
    )

    assert response.status_code == httpx.codes.CONFLICT
    await db_session.refresh(local_user)
    assert local_user.email == old_email


@pytest.mark.asyncio
async def test_atualizar_mantendo_o_proprio_email_retorna_200(
    api: httpx.AsyncClient, local_user: User
) -> None:
    response = await api.put(
        f'/api/v1/usuarios/{local_user.id}',
        headers=bearer(access_token_for(local_user.id)),
        json={**NEW_USER, 'email': local_user.email},
    )

    assert response.status_code == httpx.codes.OK


@pytest.mark.asyncio
async def test_atualizar_com_senha_curta_retorna_422(
    api: httpx.AsyncClient, local_user: User
) -> None:
    response = await api.put(
        f'/api/v1/usuarios/{local_user.id}',
        headers=bearer(access_token_for(local_user.id)),
        json={**NEW_USER, 'senha': 'curta'},
    )

    assert response.status_code == httpx.codes.UNPROCESSABLE_ENTITY


@pytest.mark.asyncio
async def test_remover_a_propria_conta_retorna_204_e_apaga_a_linha(
    api: httpx.AsyncClient, local_user: User, db_session: AsyncSession
) -> None:
    token = access_token_for(local_user.id)

    response = await api.delete(
        f'/api/v1/usuarios/{local_user.id}', headers=bearer(token)
    )

    assert response.status_code == httpx.codes.NO_CONTENT
    assert response.content == b''
    assert await _count_users(db_session) == 0
    again = await api.get('/api/v1/usuarios/me', headers=bearer(token))
    assert again.status_code == httpx.codes.UNAUTHORIZED
