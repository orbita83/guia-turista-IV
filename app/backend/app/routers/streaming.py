"""SSE do guia separado do planejamento; não cria nem altera viagens."""

import asyncio
import json
import time
import uuid
from collections.abc import AsyncIterator
from contextlib import suppress
from http import HTTPStatus
from time import perf_counter
from typing import Any

import anyio
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import StreamingResponse

from app.dependencies import CurrentUser, SessionFactoryDep, SettingsDep
from app.models import UserKind
from app.schemas.streaming import GuideStreamRequest
from app.services.auth import AuthenticatedAccount
from app.services.guide import stream_guide_with_diagnostics
from app.services.sessions import session_timing
from app.services.trip_service import count_trips_in_own_session

router = APIRouter(prefix='/api/v1/roteiros', tags=['roteiros'])
_locks_guard = asyncio.Lock()
_active_requests: set[str] = set()

# O OpenAPI não descreve eventos SSE; o exemplo e o texto abaixo cobrem isso.
SSE_EXAMPLE = (
    'event: telemetry\n'
    'data: {"stage": "started", "requestId": "a1b2", "session": {}}\n\n'
    'event: chunk\n'
    'data: {"chunk": "## Dia 1\\nChegada a Salvador...", "done": false}\n\n'
    'event: done\n'
    'data: {"done": true, "text": "## Dia 1...", "diagnostico_ia": {}}\n\n'
)
STREAM_RESPONSES: dict[int | str, dict[str, Any]] = {
    HTTPStatus.OK: {
        'description': 'Eventos SSE do guia, até `done` ou `error`',
        'content': {'text/event-stream': {'example': SSE_EXAMPLE}},
    },
    HTTPStatus.UNAUTHORIZED: {'description': 'Token ausente ou inválido'},
    HTTPStatus.CONFLICT: {
        'description': 'Guia igual já em geração para esta conta'
    },
}


def _frame(event: str, payload: dict[str, Any]) -> str:
    return (
        f'event: {event}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n'
    )


def _observe(request: Request, event: str, started: float) -> None:
    observer = getattr(request.app.state, 'stream_observer', None)
    if observer is not None:
        observer(event, perf_counter() - started)


def _resolve_request_id(request: Request) -> str:
    req_id = getattr(request.state, 'request_id', None)
    if req_id:
        return str(req_id)
    received = request.headers.get('X-Request-ID', '').strip()
    if received and len(received) <= 64:
        return received
    return uuid.uuid4().hex


def _telemetry_data(
    account: AuthenticatedAccount,
    trip_count: int | None,
    stage: str,
    started: float,
    request_id: str,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    user = account.user
    started_at_iso, duration_ms = session_timing(account.claims.auth_time)
    data: dict[str, Any] = {
        'stage': stage,
        'requestId': request_id,
        'serverTimestamp': time.time(),
        'elapsedStreamMs': round((perf_counter() - started) * 1000, 2),
        'session': {
            'userId': str(user.id),
            'displayName': user.name or 'Viajante',
            'kind': user.kind.value,
            'persistence': 'temporaria'
            if user.kind is UserKind.visitante
            else 'permanente',
            'sessionStartedAt': started_at_iso,
            'sessionDurationMs': duration_ms,
        },
    }
    if trip_count is not None:
        data['session']['userTripCount'] = trip_count
    if extra:
        data.update(extra)
    return data


@router.post(
    '/stream-guia',
    response_class=StreamingResponse,
    summary='Gera o guia do destino em streaming',
    responses=STREAM_RESPONSES,
)
async def stream_guide(
    payload: GuideStreamRequest,
    request: Request,
    user: CurrentUser,
    session_factory: SessionFactoryDep,
    settings: SettingsDep,
) -> StreamingResponse:
    """Transmite o guia por Server-Sent Events, sem criar nem alterar viagens.

    Eventos, nesta ordem:

    - `telemetry`: estágio, `requestId`, sessão e tempo decorrido; repete ao
      longo do stream e pode ser o último evento depois de `done`.
    - `chunk`: `{chunk, done: false}`, um pedaço do texto.
    - `replace`: `{text, done: false}`, troca todo o texto já recebido
      (por exemplo, quando entra o guia de contingência).
    - `done`: `{done: true, text, diagnostico_ia}`, o texto final.
    - `error`: `{code, message, done: true}`, falha que encerra o stream.

    Todo stream termina em `done` ou `error`. Depois que o stream começa, uma
    falha vira evento `error`, e não outro status HTTP. O Swagger mostra a
    resposta inteira só no fim; para ver os eventos chegando, use
    `curl -N`.
    """
    started = perf_counter()
    request_id = _resolve_request_id(request)
    context = payload.model_dump(exclude_none=True)
    key = f'{user.user.id}:{json.dumps(context, sort_keys=True, ensure_ascii=False).casefold()}'
    # Lida uma vez e com a sessão já fechada: o stream não segura conexão do
    # pool (DB-11) e não cria viagens, então o número não muda durante ele.
    trip_count = (
        await count_trips_in_own_session(session_factory, user.user.id)
        if session_factory is not None
        else None
    )

    async with _locks_guard:
        if key in _active_requests:
            _observe(request, 'conflict', started)
            raise HTTPException(
                HTTPStatus.CONFLICT,
                'Já existe uma geração de guia em andamento para este destino.',
            )
        _active_requests.add(key)

    async def events() -> AsyncIterator[str]:
        stream = stream_guide_with_diagnostics(
            payload.destino,
            api_key=settings.gemini_api_key,
            timeout_seconds=settings.gemini_timeout_seconds,
            context=context,
        )
        pending: asyncio.Task | None = None
        first_chunk = False
        outcome = 'cancelled'
        _observe(request, 'started', started)
        # 1. Telemetria inicial emitida imediatamente no canal de conexão
        yield _frame(
            'telemetry',
            _telemetry_data(
                user, trip_count, 'connected', started, request_id
            ),
        )
        try:
            while True:
                if await request.is_disconnected():
                    break
                pending = asyncio.create_task(anext(stream))
                # Poll while the provider is silent: disconnect must cancel its work.
                while not pending.done():
                    await asyncio.wait({pending}, timeout=0.1)
                    if await request.is_disconnected():
                        return
                try:
                    event, data = pending.result()
                except StopAsyncIteration:
                    outcome = 'error'
                    yield _frame(
                        'error',
                        {
                            'code': 'incomplete_stream',
                            'message': 'A geração terminou sem confirmação.',
                            'done': True,
                        },
                    )
                    break
                pending = None
                if event == 'chunk' and data.get('chunk') and not first_chunk:
                    first_chunk = True
                    _observe(request, 'first_chunk', started)
                if event == 'done':
                    outcome = 'completed'
                    if data.get('diagnostico_ia', {}).get(
                        'fallback_utilizado'
                    ):
                        _observe(request, 'fallback', started)
                elif event == 'error':
                    outcome = 'error'
                yield _frame(event, data)
                if event == 'chunk':
                    yield _frame(
                        'telemetry',
                        _telemetry_data(
                            user,
                            trip_count,
                            'streaming',
                            started,
                            request_id,
                        ),
                    )
                elif event == 'done':
                    extra_data = (
                        {'diagnostico_ia': data.get('diagnostico_ia')}
                        if data.get('diagnostico_ia')
                        else None
                    )
                    yield _frame(
                        'telemetry',
                        _telemetry_data(
                            user,
                            trip_count,
                            'completed',
                            started,
                            request_id,
                            extra=extra_data,
                        ),
                    )
                    break
                elif event == 'error':
                    break
        except asyncio.CancelledError:
            raise
        except Exception:  # noqa: BLE001 - stream failures use a safe terminal event
            outcome = 'error'
            yield _frame(
                'error',
                {
                    'code': 'stream_error',
                    'message': 'Não foi possível gerar o guia.',
                    'done': True,
                },
            )
        finally:
            # Starlette cancellation scopes can cancel cleanup awaits too.
            with anyio.CancelScope(shield=True):
                if pending is not None:
                    pending.cancel()
                    with suppress(asyncio.CancelledError, Exception):
                        await pending
                try:
                    await stream.aclose()
                finally:
                    async with _locks_guard:
                        _active_requests.discard(key)
                    _observe(request, outcome, started)

    return StreamingResponse(
        events(),
        media_type='text/event-stream',
        headers={
            'Cache-Control': 'no-cache, no-transform',
            'X-Accel-Buffering': 'no',
        },
    )
