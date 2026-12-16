# Plano: padroniza dependências, status e schemas das rotas (issue #26)

**Objetivo:** todas as rotas seguem um único padrão (`Annotated`, `HTTPStatus`, `response_model`), sem mudar nenhuma resposta. `FAST` passa sem exceções em `app/routers`, e o comando de AR-04 sai vazio.

**Estado atual:**

- `Depends()` como valor padrão com `noqa: B008` em `routers/auth.py`, `routers/trips.py`, `routers/streaming.py:128` e `main.py:286`. A composição fica em `core/dependencies.py`.
- Status numéricos em `core/dependencies.py`, `auth.py`, `trips.py` e `streaming.py`.
- `AttractionVisitUpdate` está declarado em `routers/trips.py:51` (D-04). As rotas `PATCH /{trip_id}/visitas` e `GET /minhas-viagens/json` não têm `response_model`.
- O tempo de sessão é calculado duas vezes: `auth.py:_session_timing` e `streaming.py:_resolve_session_timing` (D-06).
- `streaming.py:_resolve_user_trip_count` lê `app.dependency_overrides` (D-03).
- `core/storage.py:14` importa `services.atrativos` para validar a visita (D-02).
- `routers/roteiros.py` é um alias sem uso (D-05).

**Passos:**

1. Criar `app/dependencies.py` com as funções de `core/dependencies.py` e os apelidos `HttpClientDep`, `SettingsDep`, `CircuitBreakersDep`, `StorageDep`, `OptionalStorageDep`, `SessionFactoryDep` e `CurrentUser`. Remover `core/dependencies.py`.
2. Usar os apelidos em todas as rotas e em `main.py`, removendo os `noqa: B008`. Trocar `Query(default=-1, ...)` do GPX por `Annotated`. Trocar status numéricos por `HTTPStatus`.
3. Mover `AttractionVisitUpdate` para `schemas/trips.py`, criar `AttractionVisitResponse` e `TripExportResponse` (campos conhecidos da base, com `extra='allow'`) e declarar `response_model` nas duas rotas.
4. Criar `services/sessions.py` com uma única função de tempo de sessão e a constante `VISITOR_TTL_SECONDS`, usada por `auth.py` e `streaming.py`.
5. No stream, receber o storage por `OptionalStorageDep` e apagar a leitura de `dependency_overrides`.
6. D-02: o storage ganha `update_trip(user_id, trip_id, change)`, que aplica a mudança sob a mesma trava. A regra da visita e `UnknownAttractionError` vão para `services/trips.py`.
7. Apagar `routers/roteiros.py` e corrigir a menção a ele em `docs/api/postos.md`.
8. Tirar `FAST002` do `per-file-ignores` de `auth.py`, `streaming.py`, `trips.py` e `main.py`. Atualizar `ARCHITECTURE.md`.

**Arquivos:** criar `app/dependencies.py`, `services/sessions.py`, `tests/test_sessions.py` e este plano. Alterar `main.py`, `routers/auth.py`, `routers/trips.py`, `routers/streaming.py`, `schemas/trips.py`, `services/trips.py`, `core/storage.py`, `pyproject.toml`, `ARCHITECTURE.md`, `docs/api/postos.md` e os testes citados abaixo. Remover `core/dependencies.py` e `routers/roteiros.py`.

**Contrato HTTP:** sem mudança. O `/openapi.json` mantém caminhos, parâmetros e campos; só entram os schemas de resposta das duas rotas que não tinham.

**Banco:** sem mudança.

**Dependências:** nenhuma.

**Testes:** nenhum resultado esperado muda. Mudam só a preparação e os imports:

- 6 arquivos trocam o import de `app.core.dependencies` para `app.dependencies`;
- 5 testes de `test_streaming.py` trocam `monkeypatch.setattr(streaming, 'get_settings', ...)` por `dependency_overrides[get_settings]`;
- 2 testes de `test_http_api.py` que chamam `create_trip` diretamente passam a informar `settings`;
- o teste de visitas em `test_migrated_services.py` chama a função do service, com as mesmas asserções.

Novos: tempo de sessão (válido, ausente, nulo, inválido e no futuro), `update_trip` com viagem inexistente, atrativo fora do roteiro pelo service e exportação JSON sem acrescentar nem perder campos.

**Riscos e dúvidas:**

- `/healthz`, `/readyz` e `/circuits` em `main.py` também não têm `response_model`. Ficam para outra issue.

Aprovado pelo desenvolvedor em 16/12/2026.
