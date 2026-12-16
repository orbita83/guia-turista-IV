# ARCHITECTURE.md

Arquitetura do backend: estado atual, alvo e caminho entre os dois. As regras citadas por ID estão em `RULES.md`.

## 1. Estado atual

FastAPI em Python 3.12, sem banco de dados.

| Módulo | Responsabilidade |
| --- | --- |
| `app/main.py` | Criação da aplicação, `lifespan`, CORS, sessão, métricas, probes |
| `app/core/config.py` | `Settings`, leitura do `.env` da raiz |
| `app/core/dependencies.py` | Cliente HTTP, storage, circuit breakers e usuário atual |
| `app/core/storage.py` | `TripStorage`: contas em `viagens.json`, visitantes e sessões em memória |
| `app/core/circuit_breaker.py` | Disjuntores `weather` e `guide` |
| `app/core/operational.py`, `stream_metrics.py` | Indicadores operacionais e métricas SSE |
| `app/routers/auth.py` | Google, visitante, restauração, sessão e logout, com cookie |
| `app/routers/trips.py` | Planejar, listar, excluir, marcar visita, exportar GPX |
| `app/routers/streaming.py` | SSE do guia |
| `app/services/trips.py` | Pipeline de planejamento |
| `app/services/integrations.py` | Google, geocodificação, clima e rota |
| `app/services/guide.py` | Gemini, validação e contingência |
| `app/services/altimetria_service.py`, `postos_service.py`, `custos_service.py`, `gpx.py` | Altimetria, autonomia, custos e GPX |
| `app/services/atrativos.py`, `atrativos_osm.py` | Catálogo local e OpenStreetMap |

## 2. Arquitetura alvo

| Item | Decisão |
| --- | --- |
| Linguagem | Python 3.14 |
| Projeto | `pyproject.toml`, `uv.lock`, Taskipy |
| API | FastAPI, Pydantic v2 |
| Banco | PostgreSQL 18, SQLAlchemy 2 assíncrono, psycopg 3, Alembic |
| Autenticação | JWT HS256 (PyJWT), Argon2 (`pwdlib`) |
| Qualidade | Ruff, mypy, pytest |
| Testes | `testcontainers`, `factory-boy`, `freezegun`, `respx` |
| Execução | Docker Compose |

```text
guia-turista-IV/
├── compose.yaml
├── .env.example
└── app/backend/
    ├── pyproject.toml
    ├── uv.lock
    ├── alembic.ini
    ├── Dockerfile
    ├── .dockerignore
    ├── entrypoint.sh
    ├── migrations/versions/
    ├── app/
    │   ├── main.py              aplicação, lifespan, middlewares, probes
    │   ├── dependencies.py      composição: sessão → repository → service
    │   ├── core/
    │   │   ├── config.py        Settings
    │   │   ├── database.py      engine e fábrica de sessões
    │   │   ├── security.py      hash de senha e JWT
    │   │   ├── circuit_breaker.py
    │   │   ├── operational.py
    │   │   └── stream_metrics.py
    │   ├── models/              base.py, user.py, trip.py
    │   ├── schemas/             contratos HTTP
    │   ├── repositories/        user.py, trip.py
    │   ├── services/            regras, cálculos e integrações
    │   └── routers/             auth.py, users.py, trips.py, streaming.py
    └── tests/
        ├── conftest.py
        └── factories.py
```

### Dependências entre módulos

| Módulo | Pode importar |
| --- | --- |
| `routers` | `dependencies`, `schemas`, `services` (exceções e funções puras), `models` (só anotação), `core` |
| `dependencies` | todos, exceto `routers` |
| `services` | `repositories`, `models`, `schemas`, `core` |
| `repositories` | `models` |
| `models` | nenhum módulo da aplicação |
| `schemas` | nenhum módulo da aplicação além de `schemas` |
| `core` | só `core` |

## 3. Sessão e injeção de dependências

Engine e fábrica de sessões nascem no `lifespan` e ficam em `app.state`. A engine é encerrada com `dispose()` no shutdown. Os apelidos ficam em `app/dependencies.py`:

```python
def get_session_factory(request: Request) -> async_sessionmaker[AsyncSession]:
    return request.app.state.session_factory


type SessionFactoryDep = Annotated[
    async_sessionmaker[AsyncSession], Depends(get_session_factory)
]


async def get_session(
    factory: SessionFactoryDep,
) -> AsyncIterator[AsyncSession]:
    async with factory() as session:
        yield session


type SessionDep = Annotated[AsyncSession, Depends(get_session)]


def get_user_service(session: SessionDep) -> UserService:
    return UserService(session, UserRepository(session))


type UserServiceDep = Annotated[UserService, Depends(get_user_service)]
type CurrentUser = Annotated[User, Depends(get_current_user)]
```

Os testes substituem apenas `get_session_factory`. Isso cobre as requisições e as tarefas em segundo plano. O `lifespan` não abre conexão ao iniciar, portanto o `TestClient` não depende do banco configurado no `.env`.

## 4. Modelo de dados

```mermaid
erDiagram
    users ||--o{ trips : possui
    users {
        int id PK
        string name
        string kind "local, google, visitante"
        string email UK "nulo para visitante"
        string password_hash "só local"
        string google_sub UK "só google"
        string picture_url "nulo"
        timestamptz expires_at "só visitante"
        timestamptz created_at
        timestamptz updated_at
    }
    trips {
        uuid id PK
        int user_id FK "ON DELETE CASCADE"
        string origin
        string destination
        jsonb payload
        text_array visited_attraction_ids
        timestamptz created_at
    }
```

- `ck_users_kind_credentials` garante a credencial de cada tipo: senha e e-mail para `local`, `google_sub` para `google`, `expires_at` para `visitante`.
- `kind` usa `Enum(..., native_enum=False, create_constraint=True)`, para que um valor novo não exija alterar um tipo do PostgreSQL.
- `payload` guarda o retrato da viagem no formato JSON publicado. Campo usado em filtro, ordenação ou escrita isolada vira coluna.
- `origin`, `destination` e `visited_attraction_ids` têm a coluna como fonte da verdade. O service monta a resposta a partir dela.
- Índices: `trips(user_id, created_at)` para a listagem e `users(expires_at)` para a limpeza.
- `usuario.id` continua texto no JSON; a conversão ocorre no schema.

O visitante é uma linha em `users` com validade de duas horas. Depois de `expires_at`, o acesso é negado imediatamente. A remoção física ocorre na criação de um novo visitante e apaga as viagens por cascata. O indicador `total_roteiros_persistidos` continua sem contar viagens de visitante.

## 5. Autenticação

```mermaid
sequenceDiagram
    participant C as Cliente
    participant A as API
    participant D as PostgreSQL
    C->>A: POST /auth/token, /auth/google ou /auth/visitor
    A->>D: localiza ou cria o usuário
    A-->>C: access_token, token_type
    C->>A: requisição com Authorization: Bearer
    A->>A: valida assinatura e validade
    A->>D: busca usuário por sub
    A-->>C: resposta, ou 401
    C->>A: POST /auth/refresh_token
    A-->>C: novo access_token
```

| Configuração | Valor |
| --- | --- |
| `sub` | `str(user.id)` |
| Validade | `ACCESS_TOKEN_EXPIRE_MINUTES`, padrão 30 |
| Validade do visitante | a menor entre a padrão e `expires_at` |
| Renovação | exige token ainda válido; nunca ultrapassa `expires_at` |
| `tokenUrl` | `/api/v1/auth/token` |
| `refreshUrl` | `/api/v1/auth/refresh_token` |

`sub` usa o `id` porque visitante não tem e-mail e porque a troca de e-mail não pode invalidar ou transferir um token.

| Rota | Sem token | Outro usuário | Próprio usuário |
| --- | --- | --- | --- |
| `POST /usuarios/` | 201 | 201 | 201 |
| `GET /usuarios/me` | 401 | não se aplica | 200 |
| `PUT /usuarios/{id}` | 401 | 403 | 200 |
| `DELETE /usuarios/{id}` | 401 | 403 | 204 |
| `POST /auth/refresh_token` | 401 | não se aplica | 200 |
| `POST /roteiros/planejar` e `/stream-guia` | 401 | não se aplica | 200 |
| `GET /roteiros/minhas-viagens` | 401 | não se aplica | 200, só as suas |
| `GET /roteiros/{id}/exportar/gpx` | 401 | 404 | 200 |
| `PATCH /roteiros/{id}/visitas` | 401 | 404 | 200 |
| `DELETE /roteiros/{id}` | 401 | 204, sem efeito | 204 |

Todos os caminhos têm o prefixo `/api/v1`. O `DELETE` de viagem é idempotente: responde 204 mesmo quando nada foi removido, como hoje. Não há rota que liste usuários.

## 6. Fluxos críticos

### Planejamento

1. Validar o corpo e resolver o usuário.
2. Encerrar a transação de leitura (DB-11). Verificado: após o `commit`, a conexão volta ao pool.
3. Registrar a chave `usuário:origem:destino`. Chave ativa, ou repetida em menos de 4 segundos, responde 409.
4. Geocodificar origem e destino em paralelo.
5. Consultar clima, rota e atrativos em paralelo.
6. Gerar guia e altimetria em paralelo.
7. Calcular paradas e custos da rota e das alternativas.
8. Responder e agendar a persistência com sessão própria (DB-12).
9. Liberar a chave em `finally`.

A desconexão do cliente cancela o pipeline e nada é persistido.

Como a gravação ocorre depois da resposta, uma listagem imediata pode ainda não conter a viagem. O frontend já trata esse intervalo. Falha na gravação é registrada em log com o `request_id`.

### Streaming

A resposta já começou quando o provedor falha, portanto o erro vai no evento `error`, e não no status HTTP. A sessão do banco não fica aberta durante o stream.

## 7. Restrições de execução

- **Um worker.** A trava de requisições ativas, os disjuntores e as métricas são locais ao processo.
- **Windows.** O psycopg assíncrono não funciona no `ProactorEventLoop`. Com recarga automática a API funciona; sem ela, use `uvicorn app.main:app --loop asyncio:SelectorEventLoop`. O `conftest.py` aplica `WindowsSelectorEventLoopPolicy` quando `sys.platform == 'win32'`.
- **Alembic síncrono.** A URL `postgresql+psycopg://` atende aos dois modos; o `env.py` não precisa de engine assíncrona.
- **Caminho do `.env`.** `config.py` usa `parents[4]`. Dentro da imagem, em `/app/app/core/config.py`, esse índice não existe e a importação falha com `IndexError`. A fase 5 depende dessa correção.

## 8. Fases da migração

Cada fase tem issue, plano e PR próprios e termina com a aplicação funcionando. Uma fase não começa antes de a anterior chegar a `development`.

### Fase 1: ferramentas

- Criar `pyproject.toml` e `uv.lock`; remover os arquivos `requirements*` e `pytest.ini`.
- Subir para Python 3.14 e apontar os scripts de `package.json` para o Taskipy.
- Formatar o código em commit exclusivo, sem mudança manual.
- Corrigir os avisos automáticos e registrar o legado em `per-file-ignores`.
- Criar `tests/conftest.py` com as fixtures repetidas.

**Pronto quando:** `uv run task test` passa com os 422 testes.

Verificado em cópia do projeto: os 422 testes passam em Python 3.14 com as dependências atualizadas; o mypy acusa 2 erros novos em `tests/test_http_api.py`; as regras novas do Ruff geram 1.486 avisos, 68 corrigíveis automaticamente.

### Fase 2: estrutura

- Trocar `Depends()` padrão por apelidos `Annotated`.
- Mover a composição para `app/dependencies.py` e pagar as dívidas D-02 a D-06 e D-09.

**Pronto quando:** nenhuma resposta HTTP mudou, e `FAST` e AR-04 não acusam nada.

### Fase 3: banco

- Adicionar o serviço `banco` ao `compose.yaml`, os models, o Alembic e os repositories.
- Migrar viagens, contas Google e visitantes; manter o cookie de sessão.
- Remover `TripStorage`, `filelock` e `viagens.json`. O registro de sessões em memória vai para um módulo próprio e sai na fase 4.
- Fazer `/readyz` verificar a conexão com o banco.

**Pronto quando:** os testes de histórico passam no PostgreSQL e a viagem sobrevive ao reinício da API.

### Fase 4: JWT

- Criar cadastro, conta, login por e-mail e renovação.
- Fazer Google e visitante emitirem JWT; remover `SessionMiddleware` e `itsdangerous`.
- Liberar `Authorization` e `PUT` no CORS e desativar credenciais por cookie.
- Ajustar o cliente do frontend no mesmo PR.

**Pronto quando:** cada célula da tabela de autorização tem teste, e a SPA funciona com os três tipos de conta.

### Fase 5: contêiner da API

- Criar `Dockerfile`, `.dockerignore`, `entrypoint.sh` e o serviço `api`.
- Corrigir a resolução de caminhos de `config.py`.

**Pronto quando:** `docker compose down -v` seguido de `docker compose up -d --build` entrega a API migrada e saudável. O `down -v` apaga os dados locais e exige autorização do desenvolvedor.

## 9. Configuração alvo do projeto

Referência para a fase 1, em `app/backend/pyproject.toml`:

```toml
[tool.ruff]
line-length = 79
extend-exclude = ['migrations']

[tool.ruff.lint]
preview = true
select = ['I', 'F', 'E', 'W', 'PL', 'PT', 'FAST']

[tool.ruff.format]
preview = true
quote-style = 'single'

[tool.pytest]
testpaths = ['tests']
pythonpath = ['.']
addopts = ['-p', 'no:warnings']
asyncio_default_fixture_loop_scope = 'function'

[tool.coverage.report]
fail_under = 91

[tool.mypy]
python_version = '3.14'
exclude = ['migrations/']

[tool.taskipy.tasks]
lint = 'ruff check'
typecheck = 'mypy .'
pre_format = 'ruff check --fix'
format = 'ruff format'
run = 'fastapi dev app/main.py --port 8001'
pre_test = 'task lint && task typecheck'
test = 'pytest -x --cov=app --cov-report=term-missing'
post_test = 'coverage html'
```

`-p no:warnings` oculta o aviso `never awaited`. Antes da entrega de código assíncrono, rode também `uv run pytest -o addopts=""` e procure por ele.

## 10. Dívidas

| ID | Local | Problema | Fase |
| --- | --- | --- | --- |
| D-01 | `core/config.py` | `SECRET_KEY` tem valor aleatório padrão: cada reinício invalida os acessos e esconde erro de configuração | 4 |
| D-02 | `core/storage.py` | `core` importa `services` | 2 |
| D-03 | `routers/streaming.py` | Código de produção consulta `dependency_overrides` | 2 |
| D-04 | `routers/trips.py` | Schema `AttractionVisitUpdate` declarado no router | 2 |
| D-05 | `routers/roteiros.py` | Alias sem uso | 2 |
| D-06 | `routers/auth.py`, `routers/streaming.py` | Cálculo de tempo de sessão duplicado | 2 |
| D-07 | `services/trips.py` | `plan_trip` concentra todo o pipeline e recebe `persist` como booleano | plano próprio |
| D-08 | `routers/trips.py` | Trava e estado de requisições em variáveis de módulo | plano próprio |
| D-09 | `routers`, `main.py` | 21 usos de `Depends()` com `noqa: B008` | 2 |
| D-10 | `services/postos_service.py`, `altimetria_service.py` | `except Exception` amplo em cálculo e leitura de resposta | plano próprio |
| D-11 | `docs/arquitetura/backend.md` | Descreve módulos que não existem | a cada fase |
| D-12 | `docs/README.md` | Aponta para uma fonte que não está em `docs/` | 1 |

## 11. Decisões em aberto

São do desenvolvedor. O agente apresenta a proposta no plano da fase e não a aplica sem aprovação.

| ID | Questão | Proposta | Fase |
| --- | --- | --- | --- |
| Q-01 | Como voltar do modo visitante para a conta Google sem cookie (RN-AUT-002 e 003) | O cliente guarda o token Google e volta a usá-lo enquanto for válido; `/auth/restore-google` é removida | 4 |
| Q-02 | Efeito do logout, já que JWT não é revogável por si | Visitante: a linha é removida. Contas: o cliente descarta o token, que vence em até 30 minutos | 4 |
| Q-03 | Mesmo e-mail em conta local e Google | Responder 409, sem vínculo automático | 4 |
| Q-04 | Quem pode alterar a conta por `PUT` | Só conta `local`; as demais recebem 403 | 4 |
| Q-05 | Renovação sem limite mantém válido para sempre um token vazado | Claim `auth_time` e limite de 8 horas desde o login | 4 |
| Q-06 | Onde o frontend guarda o token | `sessionStorage` | 4 |
| Q-07 | Importar `viagens.json` locais para o banco | Não importar; são dados de desenvolvimento | 3 |
