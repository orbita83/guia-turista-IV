import asyncio
import re
import time
from http import HTTPStatus
from typing import Annotated, Any

import httpx
from fastapi import APIRouter, BackgroundTasks, HTTPException, Query, Request
from fastapi.responses import Response
from starlette.concurrency import run_in_threadpool

from app.dependencies import (
    CircuitBreakersDep,
    CurrentUser,
    HttpClientDep,
    SettingsDep,
    StorageDep,
)
from app.schemas.trips import (
    AttractionVisitResponse,
    AttractionVisitUpdate,
    TripCreateRequest,
    TripCreateResponse,
    TripExportResponse,
    TripListResponse,
    ViagemLegada,
)
from app.services.auth import AuthenticatedAccount
from app.services.gpx import generate_gpx
from app.services.sessions import storage_user_key
from app.services.trips import (
    UnknownAttractionError,
    delete_trip,
    list_trips,
    persist_trip,
    plan_trip,
    set_attraction_visit,
)

router = APIRouter(prefix='/api/v1/roteiros', tags=['roteiros'])
_locks_guard = asyncio.Lock()
_active_requests: set[str] = set()
_recent_requests: dict[str, float] = {}
_DISCONNECT_MESSAGE = 'http.disconnect'

WARNING_TIMEOUT = (
    'O serviço Gemini excedeu o tempo limite da requisição. '
    'Um guia de contingência foi gerado.'
)


def _storage_key(account: AuthenticatedAccount) -> str:
    return storage_user_key(account.user.id, account.user.kind)


def _storage_profile(account: AuthenticatedAccount) -> dict[str, Any]:
    return {
        'id': _storage_key(account),
        'nome': account.user.name,
        'email': account.user.email or '',
        'foto': account.user.picture_url or '',
        'tipo': account.user.kind.value,
    }


def _request_key(user_id: str, payload: TripCreateRequest) -> str:
    values = (
        payload.origem_cidade.strip().lower(),
        payload.origem_uf.strip().upper(),
        payload.destino_cidade.strip().lower(),
        payload.destino_uf.strip().upper(),
    )
    return f'{user_id}:{":".join(values)}'


async def _wait_for_disconnect(request: Request) -> None:
    while True:
        message = await request.receive()
        if message['type'] == _DISCONNECT_MESSAGE:
            return


@router.get('/minhas-viagens', response_model=TripListResponse)
async def get_my_trips(
    user: CurrentUser, storage: StorageDep
) -> TripListResponse:
    trips = await run_in_threadpool(list_trips, storage, _storage_key(user))
    return TripListResponse(
        viagens=[ViagemLegada.model_validate(trip) for trip in trips]
    )


@router.get(
    '/minhas-viagens/json',
    response_model=TripExportResponse,
    response_model_exclude_unset=True,
)
async def get_my_trips_json(
    user: CurrentUser, storage: StorageDep
) -> dict[str, Any]:
    """Expõe os metadados antigos da base, isolando a exportação ao usuário ativo."""
    return await run_in_threadpool(
        storage.data_for_user, _storage_key(user), _storage_profile(user)
    )


@router.post(
    '/planejar',
    response_model=TripCreateResponse,
    responses={
        HTTPStatus.UNAUTHORIZED: {'description': 'Sessão ausente ou expirada'},
        HTTPStatus.CONFLICT: {
            'description': 'Planejamento conflitante em andamento'
        },
        HTTPStatus.BAD_GATEWAY: {'description': 'Falha de serviço externo'},
    },
)
async def create_trip(
    payload: TripCreateRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    user: CurrentUser,
    client: HttpClientDep,
    storage: StorageDep,
    circuit_breakers: CircuitBreakersDep,
    settings: SettingsDep,
) -> TripCreateResponse:
    storage_key = _storage_key(user)
    profile = _storage_profile(user)
    key = _request_key(storage_key, payload)
    now = time.monotonic()
    async with _locks_guard:
        expired_keys = [
            recent
            for recent, timestamp in _recent_requests.items()
            if now - timestamp > 60
        ]
        for expired in expired_keys:
            _recent_requests.pop(expired, None)
        if (
            key in _active_requests
            or now - _recent_requests.get(key, float('-inf')) < 4
        ):
            raise HTTPException(
                status_code=HTTPStatus.CONFLICT,
                detail='Já existe um planejamento em andamento para esta rota.',
            )
        _active_requests.add(key)
        _recent_requests[key] = now

    try:
        form = payload.model_dump(exclude_none=True)
        planning = asyncio.create_task(
            plan_trip(
                form,
                profile,
                client=client,
                storage=storage,
                states=settings.states,
                gemini_api_key=settings.gemini_api_key,
                gemini_timeout_seconds=settings.gemini_timeout_seconds,
                open_elevation_api_key=settings.open_elevation_api_key,
                overpass_url=settings.overpass_url,
                circuit_breakers=circuit_breakers,
                persist=False,
            )
        )
        disconnect = asyncio.create_task(_wait_for_disconnect(request))
        try:
            done, _ = await asyncio.wait(
                (planning, disconnect),
                return_when=asyncio.FIRST_COMPLETED,
            )
            if disconnect in done:
                await disconnect
                planning.cancel()
                await asyncio.gather(planning, return_exceptions=True)
                raise asyncio.CancelledError
            trip = planning.result()
        finally:
            for task in (planning, disconnect):
                if not task.done():
                    task.cancel()
            await asyncio.gather(planning, disconnect, return_exceptions=True)
    except ValueError as exc:
        raise HTTPException(
            status_code=HTTPStatus.UNPROCESSABLE_CONTENT, detail=str(exc)
        ) from exc
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=HTTPStatus.BAD_GATEWAY,
            detail='Não foi possível consultar os serviços da viagem.',
        ) from exc
    finally:
        async with _locks_guard:
            _active_requests.discard(key)

    diagnostic = trip.get('diagnostico_ia')
    background_tasks.add_task(
        persist_trip, storage, storage_key, trip, profile
    )
    warning = None
    if (
        isinstance(diagnostic, dict)
        and 'timeout' in str(diagnostic.get('motivo', '')).lower()
    ):
        warning = WARNING_TIMEOUT
    return TripCreateResponse(
        viagem=ViagemLegada.model_validate(trip), aviso=warning
    )


@router.delete('/{trip_id}', status_code=HTTPStatus.NO_CONTENT)
async def remove_trip(
    trip_id: str, user: CurrentUser, storage: StorageDep
) -> None:
    await run_in_threadpool(delete_trip, storage, _storage_key(user), trip_id)


@router.get(
    '/{trip_id}/exportar/gpx',
    response_class=Response,
    responses={
        HTTPStatus.OK: {
            'content': {'application/gpx+xml': {}},
            'description': 'Arquivo GPX 1.1',
        },
        HTTPStatus.UNAUTHORIZED: {'description': 'Sessão ausente ou expirada'},
        HTTPStatus.NOT_FOUND: {
            'description': 'Roteiro não encontrado para a identidade ativa'
        },
    },
)
async def export_trip_gpx(
    trip_id: str,
    user: CurrentUser,
    storage: StorageDep,
    alternative: Annotated[int, Query(ge=-1)] = -1,
) -> Response:
    trips = await run_in_threadpool(storage.list_for_user, _storage_key(user))
    trip = next((item for item in trips if item.get('id') == trip_id), None)
    if trip is None:
        raise HTTPException(
            status_code=HTTPStatus.NOT_FOUND, detail='Roteiro não encontrado.'
        )
    try:
        content = await run_in_threadpool(generate_gpx, trip, alternative)
    except (TypeError, ValueError) as exc:
        raise HTTPException(
            status_code=HTTPStatus.UNPROCESSABLE_CONTENT, detail=str(exc)
        ) from exc
    filename_id = re.sub(r'[^A-Za-z0-9_-]', '-', trip_id)[:80] or 'viagem'
    return Response(
        content=content,
        media_type='application/gpx+xml',
        headers={
            'Content-Disposition': f'attachment; filename="rota-{filename_id}.gpx"'
        },
    )


@router.patch('/{trip_id}/visitas', response_model=AttractionVisitResponse)
async def update_attraction_visit(
    trip_id: str,
    payload: AttractionVisitUpdate,
    user: CurrentUser,
    storage: StorageDep,
) -> AttractionVisitResponse:
    try:
        visited_ids = await run_in_threadpool(
            set_attraction_visit,
            storage,
            _storage_key(user),
            trip_id,
            payload.atrativo_id,
            payload.visitado,
        )
    except UnknownAttractionError as exc:
        raise HTTPException(
            status_code=HTTPStatus.UNPROCESSABLE_CONTENT, detail=str(exc)
        ) from exc
    if visited_ids is None:
        raise HTTPException(
            status_code=HTTPStatus.NOT_FOUND, detail='Roteiro não encontrado.'
        )
    return AttractionVisitResponse(
        roteiro_id=trip_id,
        atrativo_id=payload.atrativo_id,
        visitado=payload.visitado,
        atrativos_visitados_ids=visited_ids,
    )
