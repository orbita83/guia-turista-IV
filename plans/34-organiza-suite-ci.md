# Plano: organizar a suíte e executar a verificação no GitHub Actions (issue #34)

**Objetivo:** `tests/` separado por camada, `test_http_api.py` dividido por domínio, sem fixture duplicada, com um teste por célula da tabela de autorização do `ARCHITECTURE.md`, e um workflow que reprova o PR em `development` ou `main` quando lint, tipos, testes, cobertura ou a verificação do frontend falham.

**Estado atual (branch da #30, PR #60):**

- 26 arquivos soltos em `app/backend/tests/`; `test_http_api.py` tem 1.494 linhas e mistura planejamento, histórico, sessão Google/visitante e rotas operacionais.
- O par `dependency_overrides[get_session_factory]` + `TestClient(app)` se repete em `test_http_api.py`, `test_gpx.py`, `test_history_isolation.py`, `test_main_observability.py` e `test_session_cleanup.py`.
- `.github/workflows/` só tem `pr-automation.yml` e `issue-closer.yml`; nenhum executa lint ou testes.
- `pyproject.toml` tem `fail_under = 91`; a medição na branch da #30 dá 93,65% com 548 testes.
- Todas as funções e métodos de teste já têm o prefixo `test_` (conferido com `grep`); a suíte passa em ordem aleatória (`uv run --with pytest-randomly pytest -p randomly`) e `uv run pytest -o addopts=""` não mostra `never awaited`.

**Passos:**

1. **Mover, em commit próprio.** `git mv` para `tests/api/`, `tests/services/`, `tests/repositories/` e `tests/core/`, cada um com `__init__.py`. As chaves de `per-file-ignores` acompanham o caminho novo, sem regra nova.
   - `api/`: rotas e contrato HTTP (`test_auth_*`, `test_users`, `test_streaming`, `test_gpx`, `test_history_isolation`, `test_main_observability`, `test_session_cleanup`, `test_schemas`, `test_http_api`).
   - `services/`: `test_altimetria_service`, `test_atrativos_osm`, `test_custos_service`, `test_guide`, `test_local_processing`, `test_migrated_services`, `test_postos_service`, `test_route_geometry`, `test_sessions`, `test_trip_service`.
   - `repositories/`: `test_trip_repository`, `test_models`.
   - `core/`: `test_circuit_breaker`, `test_config_security`, `test_security`, `test_stream_metrics`.
2. **Dividir `test_http_api.py`** em `api/test_trips_planning.py`, `api/test_trips_history.py`, `api/test_google_visitor_session.py` e `api/test_operational.py`, sem alterar o corpo dos testes. A fixture `client` e o `_test_account` vão para `tests/conftest.py` (TS-07).
3. **Remover fixtures duplicadas.** Os arquivos do estado atual passam a usar a fixture `client` compartilhada onde o teste só precisava do `TestClient` com o banco do teste.
4. **Tabela de autorização.** `api/test_authorization.py` com um teste parametrizado por célula (sem token, outro usuário, próprio usuário). As células de 200 do planejamento e do SSE, que exigem simular o pipeline inteiro, apontam para os testes que já cobrem cada uma, listados em comentário no arquivo.
5. **Workflow** `.github/workflows/verificacao.yml`, em `pull_request` para `development` e `main` e em `push` nessas branches: job do backend (Python 3.14, `uv sync --locked`, `uv run task lint`, `uv run task typecheck`, `pytest` com cobertura e Docker do runner para o `testcontainers`) e job do frontend (`npm ci`, `npm run check` e `npm test` do workspace `@guia/frontend`). Ações com versão fixa.
6. **`fail_under`** passa para o valor medido no fim, arredondado para baixo.

**Arquivos:**

- Criar: `plans/34-organiza-suite-ci.md`, `.github/workflows/verificacao.yml`, `app/backend/tests/{api,services,repositories,core}/__init__.py`, os quatro arquivos do passo 2, `api/test_authorization.py`.
- Alterar (mover): os 25 arquivos de teste; `tests/conftest.py`; `app/backend/pyproject.toml` (`per-file-ignores` e `fail_under`).
- Remover: `tests/test_http_api.py` (dividido).

**Contrato HTTP:** sem mudança. **Banco:** sem mudança. **Dependências:** nenhuma (o `pytest-randomly` só é usado com `uv run --with` para conferir a ordem aleatória).

**Testes:** o número de testes não diminui (548 antes); a bateria passa em ordem aleatória; nenhum `never awaited`; o próprio PR mostra o workflow rodando.

**Riscos e dúvidas:**

- Para o PR ser **barrado** de fato, falta marcar os jobs do workflow como verificação obrigatória na proteção de `development` e `main` (Settings › Branches). Isso é configuração do repositório, fora do código.
- Este PR parte da branch do PR #60 (#30); deve ser integrado depois dele.
