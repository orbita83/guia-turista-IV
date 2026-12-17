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

from app.dependencies import CurrentUser, OptionalStorageDep, SettingsDep
from app.models import UserKind
from app.schemas.streaming import GuideStreamRequest
from app.services.auth import AuthenticatedAccount
from app.services.guide import stream_guide_with_diagnostics
from app.services.sessions import session_timing, storage_user_key

router = APIRouter(prefix='/api/v1/roteiros', tags=['roteiros'])
_locks_guard = asyncio.Lock()
_active_requests: set[str] = set()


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


def _resolve_user_trip_count(storage: Any | None, user_id: str) -> int | None:
    if storage is not None:
        if hasattr(storage, 'count_for_user'):
            return storage.count_for_user(user_id)
        if hasattr(storage, 'list_for_user'):
            return len(storage.list_for_user(user_id))
    return None


def _telemetry_data(
    account: AuthenticatedAccount,
    storage: Any | None,
    stage: str,
    started: float,
    request_id: str,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    user = account.user
    started_at_iso, duration_ms = session_timing(account.claims.auth_time)
    trip_count = _resolve_user_trip_count(
        storage, storage_user_key(user.id, user.kind)
    )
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


@router.post('/stream-guia', response_class=StreamingResponse)
async def stream_guide(
    payload: GuideStreamRequest,
    request: Request,
    user: CurrentUser,
    storage: OptionalStorageDep,
    settings: SettingsDep,
) -> StreamingResponse:
    started = perf_counter()
    request_id = _resolve_request_id(request)
    context = payload.model_dump(exclude_none=True)
    storage_key = storage_user_key(user.user.id, user.user.kind)
    key = f'{storage_key}:{json.dumps(context, sort_keys=True, ensure_ascii=False).casefold()}'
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
            _telemetry_data(user, storage, 'connected', started, request_id),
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
                            storage,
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
                            storage,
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
