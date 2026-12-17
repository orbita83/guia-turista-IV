## Plano: Configura uv, Python 3.14, Ruff e Taskipy no backend (issue #24)

### Contexto
O backend usa Python 3.12, `requirements.lock` e Ruff sem configuração. A #24 é a primeira da fila: as outras 12 sub-issues dependem dela. **Resultado:** dependências travadas em `uv.lock` e um comando (`uv run task test`) para lint, tipos, testes e cobertura, sem mudança de comportamento.

**Estado medido hoje** (`development` em `2e57a7d`): 422 testes aprovados; cobertura 91,39% (2.844 linhas, 245 sem teste). Scripts em `app/backend/package.json` usam `uv run --with-requirements requirements.lock`.

### Passos
Branch `chore/24-ferramentas-backend`, a partir de `development`.

1. **Projeto e dependências** — commit `chore(deps)`
   - `app/backend/pyproject.toml`: `requires-python = '>=3.14'`; dependências atuais de `requirements.txt` mais `sqlalchemy[asyncio]`, `psycopg[binary]`, `alembic`, `pyjwt`, `pwdlib[argon2]`, `fastapi[standard]`; grupo `dev` com `pytest`, `pytest-asyncio`, `pytest-cov`, `testcontainers`, `factory-boy`, `freezegun`, `respx`, `ruff`, `mypy`, `taskipy`; configuração da seção 9 do `ARCHITECTURE.md`.
   - Gerar `uv.lock`, `.python-version` = `3.14`, remover `requirements.txt`, `requirements-dev.txt`, `requirements.lock` e `pytest.ini`.
   - `package.json`: `dev` → `uv run task run`; `lint` → `uv run task lint`; `check` → lint + `typecheck`; `test` → `uv run task test`; `build` → `uv run python -m compileall -q app`.
2. **Formatação** — commit exclusivo `style(repo): formata o backend com Ruff`, só com `uv run ruff format`.
3. **Lint, tipos e testes** — commit `chore(repo)`
   - `uv run ruff check --fix`; o que sobrar vai para `per-file-ignores`, só em arquivos legados (inclui `FAST` em `app/routers`, que é da #26).
   - Corrigir os 2 erros de tipo em `tests/test_http_api.py`.
   - `tests/conftest.py` com o event loop do Windows. As políticas de loop estão obsoletas no 3.14, então uso o recurso do `pytest-asyncio`.
4. **Documentação** — commit `docs(harness)`
   - `ARCHITECTURE.md` e `RULES.md`: aplicar as versões da pasta `harness/` do pacote de issues. Comparei: só mudam as decisões da issue mestra (cookie e Bearer, `visited_attractions`, GuaraCloud, decisões Q-01 a Q-07, SE-14/15, docstrings). Atualizar também "Python 3.12" na seção 1.
   - Comandos novos em `README.md`, `app/backend/README.md`, `docs/operacao/` (ambiente, runbook e roteiro de apresentação), `docs/api/{custos,postos,altimetria}.md`, árvore de `docs/arquitetura/backend.md` e docstring de `scripts/qa_demo_server.py`.
   - `docs/README.md`: corrigir a referência à fonte canônica (dívida D-12, fase 1).
   - Salvar este plano em `plans/24-ferramentas-backend.md`.
5. **Publicar:** push e PR para `development` com `Closes #24`. O merge fica para a revisão da equipe.

### Contrato, banco e dependências
- **Contrato HTTP:** sem mudança.
- **Banco:** sem mudança (as bibliotecas entram, sem uso ainda).
- **Dependências:** as listadas no passo 1. A execução baixa o Python 3.14 e os pacotes.

### Verificação
- `uv sync` em um clone limpo, em pasta temporária.
- `uv run task test`: lint, tipos, 422 testes, cobertura ≥ 91%.
- `uv run pytest -o addopts=""` sem `never awaited`.
- Na raiz: `npm run check`, `npm test`, `npm run build` e `npm run dev`, com `/healthz`, `/readyz` e `/docs` respondendo 200.
- `/openapi.json` igual antes e depois.

Sem teste novo: não há comportamento novo, e os 422 existentes são a garantia.

### Riscos
- **Diff grande:** a formatação toca quase todo o backend. Por isso a #24 precisa entrar antes de alguém abrir outra branch.
- **Cobertura no limite:** são só 0,39 ponto de folga sobre o piso de 91%.
- **Python 3.14:** cada integrante precisa rodar `uv sync` depois do merge.

### Desvios na execução

- O mypy apontou 5 erros, e não 2: os outros 3 estavam em `test_config_security.py` e `test_local_processing.py`, também corrigidos.
- `extend-exclude` inclui `*.md`, porque o `ruff format` em modo preview alterava a transcrição da atividade.

- A `development` trouxe o PR #42 durante a execução. Emenda aprovada: `run-backend-python.mjs` passa a usar `uv run python`, e o `.coveragerc` foi removido, mantendo no `pyproject.toml` o piso de 91% das linhas (a cobertura do backend deixa de contar ramos).
- Correção da emenda: o `.coveragerc` foi restaurado, porque o `test:coverage` do husky depende dele (80% com ramos). O `task test` usa `--cov-config=pyproject.toml` e mantém 91% das linhas.
