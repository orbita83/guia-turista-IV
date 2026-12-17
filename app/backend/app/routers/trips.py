import asyncio
import re
import time
from http import HTTPStatus
from typing import Annotated, Any
from uuid import UUID

import httpx
from fastapi import (
    APIRouter,
    BackgroundTasks,
    HTTPException,
    Path,
    Query,
    Request,
)
from fastapi.responses import Response
from starlette.concurrency import run_in_threadpool

from app.dependencies import (
    CircuitBreakersDep,
    CurrentUser,
    HttpClientDep,
    SessionFactoryDep,
    SettingsDep,
    TripServiceDep,
)
from app.schemas.trips import (
    AttractionVisitResponse,
    AttractionVisitUpdate,
    TripCreateRequest,
    TripCreateResponse,
    TripDetailResponse,
    TripExportResponse,
    TripListQuery,
    TripListResponse,
    ViagemLegada,
)
from app.services.gpx import generate_gpx
from app.services.integrations import CityNotFoundInStateError
from app.services.trip_service import (
    UnknownAttractionError,
    parse_trip_id,
    persist_trip_in_background,
)
from app.services.trips import plan_trip

router = APIRouter(prefix='/api/v1/roteiros', tags=['roteiros'])
_locks_guard = asyncio.Lock()
_active_requests: set[str] = set()
_recent_requests: dict[str, float] = {}
_DISCONNECT_MESSAGE = 'http.disconnect'

WARNING_TIMEOUT = (
    'O serviço Gemini excedeu o tempo limite da requisição. '
    'Um guia de contingência foi gerado.'
)


TRIP_NOT_FOUND = 'Roteiro não encontrado.'
TRIP_NOT_FOUND_RESPONSE: dict[int | str, dict[str, Any]] = {
    HTTPStatus.NOT_FOUND: {
        'description': 'Roteiro não encontrado para a identidade ativa'
    }
}
UNAUTHORIZED_RESPONSE: dict[int | str, dict[str, Any]] = {
    HTTPStatus.UNAUTHORIZED: {'description': 'Sessão ausente ou expirada'}
}

type TripIdPath = Annotated[str, Path(min_length=1, max_length=64)]


def _trip_id_or_404(raw_id: str) -> UUID:
    trip_id = parse_trip_id(raw_id)
    if trip_id is None:
        raise HTTPException(
            status_code=HTTPStatus.NOT_FOUND, detail=TRIP_NOT_FOUND
        )
    return trip_id


def _request_key(user_id: int, payload: TripCreateRequest) -> str:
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


@router.get(
    '/minhas-viagens',
    response_model=TripListResponse,
    summary='Lista as viagens da conta',
    responses=UNAUTHORIZED_RESPONSE,
)
async def get_my_trips(
    user: CurrentUser,
    service: TripServiceDep,
    page: Annotated[TripListQuery, Query()],
) -> TripListResponse:
    """Lista as viagens da conta, sem traçado nem relevo.

    A viagem completa vem de `GET /api/v1/roteiros/{trip_id}`.
    """
    trips = await service.list_trip_summaries(
        user.user.id, offset=page.offset, limit=page.limit
    )
    return TripListResponse(
        viagens=[ViagemLegada.model_validate(trip) for trip in trips]
    )


@router.get(
    '/minhas-viagens/json',
    response_model=TripExportResponse,
    summary='Exporta as viagens da conta em JSON',
    response_model_exclude_unset=True,
    responses=UNAUTHORIZED_RESPONSE,
)
async def get_my_trips_json(
    user: CurrentUser, service: TripServiceDep
) -> dict[str, Any]:
    """Expõe os metadados antigos da base, isolando a exportação ao usuário ativo."""
    return await service.export_user_data(user.user)


@router.post(
    '/planejar',
    response_model=TripCreateResponse,
    summary='Planeja uma viagem',
    responses={
        HTTPStatus.UNAUTHORIZED: {'description': 'Sessão ausente ou expirada'},
        HTTPStatus.CONFLICT: {
            'description': 'Planejamento conflitante em andamento'
        },
        HTTPStatus.BAD_GATEWAY: {'description': 'Falha de serviço externo'},
        HTTPStatus.UNPROCESSABLE_CONTENT: {
            'description': 'Cidade não encontrada na UF informada'
        },
        HTTPStatus.SERVICE_UNAVAILABLE: {
            'description': 'Banco de dados indisponível'
        },
    },
)
async def create_trip(
    payload: TripCreateRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    user: CurrentUser,
    client: HttpClientDep,
    session_factory: SessionFactoryDep,
    circuit_breakers: CircuitBreakersDep,
    settings: SettingsDep,
) -> TripCreateResponse:
    """Calcula rota, custos, clima e atrativos e salva a viagem na conta.

    O mesmo planejamento repetido pela mesma conta em menos de 60 segundos,
    ou ainda em andamento, responde 409.
    """
    if session_factory is None:
        raise HTTPException(
            status_code=HTTPStatus.SERVICE_UNAVAILABLE,
            detail='Banco de dados indisponível.',
        )
    key = _request_key(user.user.id, payload)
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
                client=client,
                states=settings.states,
                gemini_api_key=settings.gemini_api_key,
                gemini_timeout_seconds=settings.gemini_timeout_seconds,
                open_elevation_api_key=settings.open_elevation_api_key,
                overpass_url=settings.overpass_url,
                circuit_breakers=circuit_breakers,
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
    except (CityNotFoundInStateError, ValueError) as exc:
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
    # Sessão própria na tarefa de fundo: nenhuma conexão fica presa ao
    # planejamento, e desconexão antes daqui não grava nada (DB-11, DB-12).
    background_tasks.add_task(
        persist_trip_in_background,
        session_factory,
        user.user.id,
        trip,
        request_id=getattr(request.state, 'request_id', None),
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


@router.get(
    '/{trip_id}',
    response_model=TripDetailResponse,
    summary='Consulta uma viagem completa',
    responses={**UNAUTHORIZED_RESPONSE, **TRIP_NOT_FOUND_RESPONSE},
)
async def get_trip(
    trip_id: TripIdPath, user: CurrentUser, service: TripServiceDep
) -> TripDetailResponse:
    """Devolve a viagem da conta com traçado, alternativas e relevo."""
    trip = await service.get_trip(user.user.id, _trip_id_or_404(trip_id))
    if trip is None:
        raise HTTPException(
            status_code=HTTPStatus.NOT_FOUND, detail=TRIP_NOT_FOUND
        )
    return TripDetailResponse(viagem=ViagemLegada.model_validate(trip))


@router.delete(
    '/{trip_id}',
    status_code=HTTPStatus.NO_CONTENT,
    summary='Exclui uma viagem',
    responses=UNAUTHORIZED_RESPONSE,
)
async def remove_trip(
    trip_id: TripIdPath, user: CurrentUser, service: TripServiceDep
) -> None:
    """Exclui a viagem da conta.

    Viagem inexistente ou de outra conta também responde 204.
    """
    parsed_id = parse_trip_id(trip_id)
    # Remover viagem inexistente ou alheia continua respondendo 204.
    if parsed_id is not None:
        await service.delete_trip(user.user.id, parsed_id)


@router.get(
    '/{trip_id}/exportar/gpx',
    response_class=Response,
    summary='Baixa a rota em GPX',
    responses={
        HTTPStatus.OK: {
            'content': {'application/gpx+xml': {}},
            'description': 'Arquivo GPX 1.1',
        },
        **UNAUTHORIZED_RESPONSE,
        **TRIP_NOT_FOUND_RESPONSE,
        HTTPStatus.UNPROCESSABLE_CONTENT: {
            'description': 'Roteiro sem geometria exportável'
        },
    },
)
async def export_trip_gpx(
    trip_id: TripIdPath,
    user: CurrentUser,
    service: TripServiceDep,
    alternative: Annotated[
        int,
        Query(
            ge=-1,
            description='Índice da rota alternativa; -1 exporta a principal',
        ),
    ] = -1,
) -> Response:
    """Gera um arquivo GPX 1.1 da rota, para abrir em apps de navegação."""
    trip = await service.get_trip(user.user.id, _trip_id_or_404(trip_id))
    if trip is None:
        raise HTTPException(
            status_code=HTTPStatus.NOT_FOUND, detail=TRIP_NOT_FOUND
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


@router.patch(
    '/{trip_id}/visitas',
    response_model=AttractionVisitResponse,
    summary='Marca ou desmarca um atrativo visitado',
    responses={
        **UNAUTHORIZED_RESPONSE,
        **TRIP_NOT_FOUND_RESPONSE,
        HTTPStatus.UNPROCESSABLE_CONTENT: {
            'description': 'Atrativo não pertence ao roteiro'
        },
    },
)
async def update_attraction_visit(
    trip_id: TripIdPath,
    payload: AttractionVisitUpdate,
    user: CurrentUser,
    service: TripServiceDep,
) -> AttractionVisitResponse:
    """Marca (`visitado: true`) ou desmarca um atrativo do roteiro."""
    parsed_id = _trip_id_or_404(trip_id)
    change = (
        service.mark_attraction_visited
        if payload.visitado
        else service.unmark_attraction_visited
    )
    try:
        visited_ids = await change(
            user.user.id, parsed_id, payload.atrativo_id
        )
    except UnknownAttractionError as exc:
        raise HTTPException(
            status_code=HTTPStatus.UNPROCESSABLE_CONTENT, detail=str(exc)
        ) from exc
    if visited_ids is None:
        raise HTTPException(
            status_code=HTTPStatus.NOT_FOUND, detail=TRIP_NOT_FOUND
        )
    return AttractionVisitResponse(
        roteiro_id=trip_id,
        atrativo_id=payload.atrativo_id,
        visitado=payload.visitado,
        atrativos_visitados_ids=visited_ids,
    )
