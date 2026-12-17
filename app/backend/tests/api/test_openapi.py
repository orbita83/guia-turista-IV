"""Garante que o Swagger e o ReDoc documentam a API inteira (issue #33)."""

from typing import Any

import pytest
from fastapi.dependencies.models import Dependant
from fastapi.routing import APIRoute
from pydantic import BaseModel

from app.dependencies import get_current_account
from app.main import app
from app.routers import auth, streaming, tokens, trips, users
from app.schemas.auth import GoogleLoginRequest
from app.schemas.streaming import GuideStreamRequest
from app.schemas.trips import AttractionVisitUpdate, TripCreateRequest
from app.schemas.users import AccountCreate, AccountUpdate

SCHEMA = app.openapi()
# O FastAPI 0.168 embrulha os routers incluídos; as rotas vêm de cada um.
ROUTES = [
    route
    for router in (app, auth.router, tokens.router, users.router)
    + (trips.router, streaming.router)
    for route in router.routes
    if isinstance(route, APIRoute) and route.include_in_schema
]


def _methods(route: APIRoute) -> list[str]:
    return sorted(route.methods or ())


def _route_id(route: APIRoute) -> str:
    return f'{_methods(route)[0]} {route.path}'


def _requires_login(dependant: Dependant) -> bool:
    return any(
        dep.call is get_current_account or _requires_login(dep)
        for dep in dependant.dependencies
    )


def _operations(route: APIRoute) -> list[dict[str, Any]]:
    return [SCHEMA['paths'][route.path][m.lower()] for m in _methods(route)]


def test_lista_de_rotas_cobre_todo_o_openapi() -> None:
    operations = sum(len(item) for item in SCHEMA['paths'].values())

    assert sum(len(_methods(route)) for route in ROUTES) == operations


@pytest.mark.parametrize('route', ROUTES, ids=_route_id)
def test_rota_tem_resumo_escrito_e_tag_descrita(route: APIRoute) -> None:
    described_tags = {tag['name'] for tag in SCHEMA['tags']}

    assert route.summary, 'resumo gerado do nome da função'
    assert route.tags
    assert set(route.tags) <= described_tags


@pytest.mark.parametrize(
    'route',
    [route for route in ROUTES if _requires_login(route.dependant)],
    ids=_route_id,
)
def test_rota_protegida_declara_401(route: APIRoute) -> None:
    for operation in _operations(route):
        assert '401' in operation['responses']


def test_token_url_aponta_para_rota_de_login_existente() -> None:
    flows = SCHEMA['components']['securitySchemes']['OAuth2PasswordBearer']
    token_url = flows['flows']['password']['tokenUrl']

    assert 'post' in SCHEMA['paths'][token_url]


def test_stream_do_guia_documenta_eventos_sse() -> None:
    operation = SCHEMA['paths']['/api/v1/roteiros/stream-guia']['post']

    assert 'text/event-stream' in operation['responses']['200']['content']
    for event in ('telemetry', 'chunk', 'replace', 'done', 'error'):
        assert f'`{event}`' in operation['description']


@pytest.mark.parametrize(
    'model',
    [
        AccountCreate,
        AccountUpdate,
        GoogleLoginRequest,
        GuideStreamRequest,
        AttractionVisitUpdate,
        TripCreateRequest,
    ],
    ids=lambda model: model.__name__,
)
def test_exemplo_de_entrada_e_aceito_pelo_schema(
    model: type[BaseModel],
) -> None:
    examples = model.model_json_schema()['examples']

    assert examples
    for example in examples:
        model.model_validate(example)
