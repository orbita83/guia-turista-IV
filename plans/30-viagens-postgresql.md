# Plano: ligar as rotas de viagem ao PostgreSQL e remover o JSON (issue #30)

**Objetivo:** todas as rotas de viagem (planejar, listar, exportar JSON, excluir, marcar visita, GPX), o `userTripCount` do SSE e a telemetria operacional usam o `TripService` da #28. Nenhum código de persistência em arquivo sobra: `git grep -E "TripStorage|viagens.json|filelock" app` sai vazio.

**Estado atual:**

- `app/backend/app/routers/trips.py` chama `TripStorage` (`app/core/storage.py`) via `StorageDep`, com chave `storage_user_key` (`services/sessions.py:42`).
- `routers/streaming.py:50` lê `userTripCount` do `TripStorage` a cada telemetria; `main.py:270` conta os roteiros globais pelo arquivo.
- `main.py:112` copia o `viagens.json` legado no startup (`config.py:59`); `compose.yaml` monta o volume `/dados` com `TRIPS_FILE`.
- `services/trip_service.py` e `repositories/trip.py` (PR #56) já cobrem listar, obter, criar, excluir, marcar visita, contar e exportar, além de `persist_trip_in_background` com sessão própria.

**Passos:**

1. **Rotas no banco.** `dependencies.py` ganha `TripServiceDep` e perde `StorageDep`/`OptionalStorageDep`. `routers/trips.py` passa a chamar o `TripService`; o planejamento não abre sessão durante `plan_trip` (DB-11) e agenda `persist_trip_in_background` com a fábrica e dados simples (DB-12). O SSE conta as viagens uma vez, em sessão curta, antes de abrir o stream; a telemetria operacional usa `count_persisted`. ID de viagem que não é UUID é tratado como inexistente (404 no GPX e na visita, 204 sem efeito no `DELETE`, como hoje).
2. **Remoção do JSON.** Apagar `core/storage.py`, `persist`/`storage` de `plan_trip`, as funções legadas de `services/trips.py`, `storage_user_key`, `trips_file`/`legacy_trips_file`/`migrate_legacy_trips_file`, `filelock` (`pyproject.toml` e `uv.lock`), as entradas de `viagens.json` em `.gitignore`/`.dockerignore` e o volume `/dados` + `TRIPS_FILE` do `compose.yaml`. `/readyz` deixa de exigir o storage.
3. **Testes.** Migrar `test_http_api.py`, `test_gpx.py`, `test_local_processing.py`, `test_main_observability.py`, `test_migrated_services.py` e `test_streaming.py` para as fixtures de banco; apagar `test_history_isolation.py` (testava só o `TripStorage`; o isolamento por usuário fica coberto pelos testes de rota e do repository). Novo teste prova que nenhuma sessão do banco fica aberta durante o planejamento e durante o SSE, que desconectar não grava e que a viagem sobrevive a uma nova instância da API.
4. **Documentação.** Atualizar `docs/arquitetura/backend.md`, `docs/operacao/execucao-e-runbook.md`, `docs/api/contratos.md` e a tabela de `ARCHITECTURE.md`.

**Arquivos:**

- Criar: `plans/30-viagens-postgresql.md`.
- Alterar: `app/backend/app/{main.py,dependencies.py,core/config.py,core/operational.py,routers/trips.py,routers/streaming.py,services/trips.py,services/trip_service.py,services/sessions.py}`, `app/backend/pyproject.toml`, `app/backend/uv.lock`, `app/backend/.dockerignore`, `.gitignore`, `compose.yaml`, os testes do passo 3, as docs do passo 4.
- Remover: `app/backend/app/core/storage.py`, `app/backend/tests/test_history_isolation.py`.

**Contrato HTTP:** mesmos campos e status. Única diferença de valor: na exportação `/minhas-viagens/json`, a chave em `usuarios` e o `perfil.id` do visitante passam de `visitante_<id>` para `<id>`, como já acontece com contas local e Google. Os IDs de viagem já eram UUID gerados pelo planejamento.

**Banco:** sem mudança; usa `trips` e `visited_attractions` da #25.

**Dependências:** remove `filelock`.

**Testes:** sucesso, 401, 404 de viagem de outro usuário, 422 de atrativo desconhecido, desconexão sem gravação, nenhuma sessão aberta durante planejamento e SSE, persistência após reiniciar a API. Frontend roda sem alteração.

**Riscos e dúvidas:**

- Viagens antigas em `viagens.json` não são importadas (fora do escopo, Q-07).
- O `userTripCount` passa a ser lido uma vez por stream, não a cada evento; o stream não cria viagens, então o valor não muda durante ele.
