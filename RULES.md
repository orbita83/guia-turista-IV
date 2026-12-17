# RULES.md

Regras do código. Cada regra tem um ID para citação em planos, revisões e PRs.

- **Deve / não pode:** obrigatório.
- **Prefira:** padrão; o desvio é justificado no PR.

Código anterior a estas regras está listado em `ARCHITECTURE.md`, seção Dívidas. Ele não autoriza repetir o padrão antigo. Ao alterar uma função legada, aplique as regras ao trecho alterado; a refatoração do restante precisa de plano próprio.

## 1. Camadas (AR)

```text
router → service → repository → PostgreSQL
              └──→ integração → provedor HTTP
```

| ID | Regra |
| --- | --- |
| AR-01 | Router só faz HTTP: recebe dependências, chama um service, traduz exceção de domínio em `HTTPException` e devolve schema. Não calcula, não monta query, não chama `commit`. |
| AR-02 | Service concentra regra de negócio e transação. Não importa FastAPI ou Starlette e não conhece status HTTP. |
| AR-03 | Repository é o único lugar com `select`, `insert`, `update` e `delete`. Não faz `commit`, não chama provedor e não levanta `HTTPException`. |
| AR-04 | `app/core` não importa `routers`, `services`, `repositories` nem `models`. A composição de dependências fica em `app/dependencies.py`. |
| AR-05 | Todo endpoint JSON declara `response_model`. O router pode devolver o model, mas só o schema define o que é publicado. |
| AR-06 | Service recebe dependências pelo construtor ou por argumento. Não instancia cliente HTTP, engine ou sessão. |
| AR-07 | Código de produção não lê `app.dependency_overrides` nem tem desvio para teste. |
| AR-08 | Abstração nova exige dois usos reais ou uma fronteira de I/O. Não crie classe base, fábrica ou interface por antecipação. |

Verificação de AR-04 (deve sair vazia quando a dívida D-02 for paga):

```bash
git grep -nE "from app\.(routers|services|repositories|models)" -- app/backend/app/core
```

## 2. API HTTP (API)

| ID | Regra |
| --- | --- |
| API-01 | Todo endpoint fica sob `/api/v1`, em `APIRouter(prefix=..., tags=[...])`. Exceções: `/healthz`, `/readyz`, `/metrics`, `/circuits`. |
| API-02 | Recurso é substantivo no plural. Verbo só em ação sem CRUD equivalente, como `/roteiros/planejar`. Caminhos existentes não são renomeados sem mudança de contrato aprovada. |
| API-03 | Dependência usa `Annotated` com apelido `type`. `Depends()` como valor padrão é proibido. |
| API-04 | Path, query, header e formulário têm limites declarados com `Path`, `Query`, `Header` e `Form`. |
| API-05 | Query com dois ou mais campos relacionados vira schema com `extra='forbid'`. |
| API-06 | Listagem nova usa `offset >= 0` e `1 <= limit <= 100`, com ordenação determinística. |
| API-07 | Status vem de `HTTPStatus`, nunca de número literal. |
| API-08 | Erro mantém o envelope `{"detail": ...}`. A mensagem é em português e não expõe exceção, SQL, caminho ou resposta de provedor. |
| API-09 | Coleção declarada com `'/'` é chamada com a barra final por clientes e testes, para evitar o redirecionamento 307. |
| API-10 | Endpoint declara em `responses` os erros que pode produzir. |

| Status | Uso |
| --- | --- |
| 200 | leitura ou atualização |
| 201 | recurso criado |
| 204 | remoção, sem corpo |
| 401 | token ausente, inválido ou vencido |
| 403 | identidade válida sem permissão sobre a conta |
| 404 | recurso inexistente ou pertencente a outro usuário |
| 409 | e-mail repetido ou planejamento já em andamento |
| 422 | entrada rejeitada pela validação |
| 502 | provedor indispensável falhou |
| 503 | recurso interno indisponível |

```python
router = APIRouter(prefix='/api/v1/usuarios', tags=['usuarios'])


@router.post(
    '/',
    status_code=HTTPStatus.CREATED,
    response_model=UserResponse,
    responses={HTTPStatus.CONFLICT: {'description': 'E-mail já cadastrado'}},
)
async def create_user(payload: UserCreate, service: UserServiceDep) -> User:
    try:
        return await service.register(payload)
    except EmailAlreadyRegisteredError as exc:
        raise HTTPException(
            status_code=HTTPStatus.CONFLICT, detail='E-mail já cadastrado'
        ) from exc
```

## 3. Schemas (SC)

| ID | Regra |
| --- | --- |
| SC-01 | Entrada e saída têm schemas separados. Senha, hash, `google_sub` e token de provedor nunca aparecem em schema de saída. |
| SC-02 | Schemas ficam em `app/schemas`, nunca dentro de router. |
| SC-03 | Entrada nova usa `ConfigDict(extra='forbid')`. |
| SC-04 | Restrição usa `Annotated[T, Field(...)]`. Regra de um campo: `field_validator`. Regra entre campos: `model_validator(mode='after')`. |
| SC-05 | Não escreva validador que repete o que `Field` já garante. |
| SC-06 | Todo texto tem `max_length`, e toda lista tem tamanho máximo. Número de ponto flutuante usa `allow_inf_nan=False`. |
| SC-07 | Dinheiro é `Decimal` com `max_digits` e `decimal_places`. |
| SC-08 | Conjunto fechado de valores é `Enum` ou `Literal`, nunca `str` livre. |
| SC-09 | Valor padrão dinâmico usa `default_factory`. |
| SC-10 | `dict[str, Any]` só é aceito em dado legado ou resposta bruta de provedor, e não atravessa mais de uma camada. |

```python
class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: Annotated[str, BeforeValidator(str)]
    nome: Annotated[str, Field(validation_alias='name')]
    tipo: Annotated[
        Literal['local', 'google', 'visitante'],
        Field(validation_alias='kind'),
    ]
```

## 4. Banco de dados (DB)

| ID | Regra |
| --- | --- |
| DB-01 | Model usa `Mapped[...]` com `mapped_column`. Nulidade vem de `| None`. |
| DB-02 | `Base` combina `MappedAsDataclass` e `DeclarativeBase`, com `naming_convention`. Todo `CheckConstraint` tem `name`. |
| DB-03 | Coluna preenchida pelo banco usa `init=False`. Chave inteira nova usa `Identity()`. |
| DB-04 | Instante é `DateTime(timezone=True)` com `server_default=func.now()`. Nunca `default=datetime.now()`. |
| DB-05 | Todo `String` tem tamanho igual ao `max_length` do schema. Dinheiro é `Numeric`. |
| DB-06 | Unicidade, chave estrangeira e faixa de valores são garantidas no banco, além da validação da API. `ForeignKey` declara `ondelete`. |
| DB-07 | Todo model novo é importado em `app/models/__init__.py`; sem isso o Alembic não o enxerga. |
| DB-08 | A conexão é assíncrona: `create_async_engine`, `AsyncSession` e `expire_on_commit=False`. |
| DB-09 | Só o service chama `commit` e `rollback`. Uma operação de negócio equivale a uma transação. |
| DB-10 | Conflito de unicidade é tratado pelo `IntegrityError` no `commit`, seguido de `rollback` e exceção de domínio. Consultar antes não substitui a constraint. |
| DB-11 | Nenhuma transação fica aberta durante chamada a provedor ou streaming. Encerre a leitura com `commit` antes da espera. |
| DB-12 | `BackgroundTasks` recebe dados simples e abre a própria sessão pela fábrica. Nunca recebe a sessão da requisição nem um model. |
| DB-13 | Alteração interna em JSONB não é detectada pelo ORM: atribua um objeto novo à coluna. |
| DB-14 | Coluna com `onupdate` não é recarregada depois de um `UPDATE`: chame `await session.refresh(obj)` antes de lê-la, ou ocorre `MissingGreenlet`. |
| DB-15 | Leitura seguida de escrita do mesmo registro usa `with_for_update()` ou `UPDATE` atômico. |
| DB-16 | Toda consulta a viagem filtra por `user_id` na própria query, não depois da leitura. |

```python
class UserService:
    def __init__(self, session: AsyncSession, users: UserRepository) -> None:
        self._session = session
        self._users = users

    async def register(self, payload: UserCreate) -> User:
        password_hash = await run_sync(
            hash_password, payload.senha.get_secret_value()
        )
        user = User(
            name=payload.nome,
            kind=UserKind.local,
            email=payload.email,
            password_hash=password_hash,
        )
        self._users.add(user)
        try:
            await self._session.commit()
        except IntegrityError as exc:
            await self._session.rollback()
            raise EmailAlreadyRegisteredError from exc
        return user
```

`run_sync` é `anyio.to_thread.run_sync`, que mantém o service sem importar Starlette.

### Migrações (MG)

| ID | Regra |
| --- | --- |
| MG-01 | Esquema só muda por Alembic. `create_all` é exclusivo dos testes. |
| MG-02 | Gere com `alembic revision --autogenerate -m "..."` e leia o arquivo inteiro antes de aplicar. |
| MG-03 | `downgrade` funciona. Antes do PR, execute `upgrade head`, `downgrade -1` e `upgrade head`. |
| MG-04 | `uv run alembic check` não pode apontar diferença. |
| MG-05 | Migração já integrada em `development` é imutável. A correção é uma migração nova. |
| MG-06 | Coluna obrigatória em tabela com dados entra em três passos: anulável, preenchimento, `NOT NULL`. |
| MG-07 | Um PR não deixa mais de uma `head`. Em conflito, recrie a sua migração sobre a mais recente. |

## 5. Assincronicidade (AS)

| ID | Regra |
| --- | --- |
| AS-01 | Endpoint com I/O é `async def`, e toda espera tem `await`. |
| AS-02 | Código bloqueante não roda no event loop: Argon2, SDK síncrono, arquivo e cálculo longo vão para thread. |
| AS-03 | `RuntimeWarning: coroutine ... was never awaited` é defeito, mesmo com o teste verde. |
| AS-04 | `asyncio.gather` só entre operações independentes. Não compartilhe a mesma `AsyncSession` entre elas. |
| AS-05 | `asyncio.CancelledError` é sempre propagado. Não vira fallback nem falha de provedor. |
| AS-06 | Tarefa criada com `create_task` é aguardada ou cancelada em `finally`. |
| AS-07 | Lock nunca fica retido durante I/O externo. Chave de requisição ativa é liberada em `finally`. |
| AS-08 | O cliente HTTP é o `httpx.AsyncClient` do `lifespan`. Não crie cliente por requisição. |

## 6. Autenticação e segurança (SE)

| ID | Regra |
| --- | --- |
| SE-01 | Senha é gravada só como hash Argon2 (`PasswordHash.recommended()` da `pwdlib`), no cadastro e em toda troca. |
| SE-02 | `SECRET_KEY` é obrigatória, sem valor padrão, com 32 bytes ou mais. Sem ela a API não inicia. |
| SE-03 | JWT contém apenas `sub`, `exp` e claims definidas em `ARCHITECTURE.md`. `sub` é o `id` do usuário em texto. Nunca coloque e-mail, nome ou dado sensível. |
| SE-04 | `decode` recebe a lista explícita de algoritmos e captura `InvalidTokenError`, a classe base. |
| SE-05 | Toda requisição autenticada confirma no banco que o usuário existe e, se visitante, que não expirou. |
| SE-06 | Login com e-mail inexistente ou senha errada devolve a mesma resposta 401. |
| SE-07 | Conta: comparar o `id` do token com o do caminho e responder 403 antes de consultar o alvo. Viagem: filtrar por `user_id` e responder 404. |
| SE-08 | Identidade vem só do token. `user_id` recebido em corpo, query ou header é ignorado. |
| SE-09 | Resposta 401 inclui `WWW-Authenticate: Bearer`. |
| SE-10 | Log não contém senha, token, hash, e-mail, credencial Google nem corpo de requisição. |
| SE-11 | Configuração entra por `Settings`. `os.getenv` fora de `app/core/config.py` é proibido. |
| SE-12 | Variável nova entra também em `.env.example`, sem valor real e sem aspas. |
| SE-13 | Segredo versionado por engano é trocado. Apagar o commit não resolve. |
| SE-14 | O cookie do token usa `HttpOnly`, `SameSite=Lax` e, fora do desenvolvimento, `Secure`. O frontend nunca lê nem guarda o token. |
| SE-15 | CORS lista origens explícitas. `*` é proibido. |

## 7. Integrações externas (IN)

| ID | Regra |
| --- | --- |
| IN-01 | Chamada externa tem timeout explícito e valida status, formato e faixa da resposta. |
| IN-02 | Falha de clima, guia, altimetria ou atrativos degrada o campo e mantém o planejamento. O diagnóstico informa o fallback. |
| IN-03 | Dado de contingência é identificado como tal. Nunca apresente estimativa como medição. |
| IN-04 | O circuit breaker conta falha do provedor. Erro de entrada, chave ausente e cancelamento não contam. |
| IN-05 | Texto do usuário enviado ao Gemini é sanitizado e tratado como dado, não como instrução. |
| IN-06 | Eventos SSE existentes (`telemetry`, `chunk`, `replace`, `done`, `error`) são contrato. Todo stream emite `done` ou `error`, salvo desconexão; depois de `done` só pode vir um último `telemetry`. |

## 8. Python e qualidade (QL)

| ID | Regra |
| --- | --- |
| QL-01 | Classes, funções, variáveis, módulos, tabelas e colunas em inglês. Campos JSON, parâmetros de URL, mensagens, documentação, issues e commits em português. |
| QL-02 | Atributo de schema usa o nome do campo JSON (`origem_cidade`). Na entrada, o service converte para os nomes em inglês. Na saída, o schema usa `validation_alias`. |
| QL-03 | Renomear identificador legado só dentro de refatoração planejada, sem mudar o JSON. |
| QL-04 | Toda função tem tipos nos parâmetros e no retorno. `Any` exige fronteira não tipada. |
| QL-05 | `noqa` e `type: ignore` indicam o código e o motivo na mesma linha. `per-file-ignores` só cobre arquivo legado, e a lista só diminui. |
| QL-06 | Função faz uma coisa. Respeite os limites do Ruff: 5 argumentos, 12 desvios, 15 variáveis locais, 50 instruções, 6 retornos. Estourou, divida; não aumente o limite. |
| QL-07 | Parâmetro booleano que troca o comportamento vira duas funções. |
| QL-08 | Número ou texto com significado vira constante ou `Enum`. |
| QL-09 | Capture a exceção específica e preserve a causa com `raise ... from exc`. `except Exception` só em fronteira de stream ou limpeza, com log. |
| QL-10 | Exceção de domínio tem classe própria. Não use `ValueError` genérico como fluxo entre camadas. |
| QL-11 | Estado mutável em módulo é proibido, exceto registro de métricas e a trava de requisições ativas. |
| QL-12 | Módulo, classe e função pública novos têm docstring curta em português. Comentário explica motivo ou restrição, não repete o código. Sem código comentado; `TODO` só com número de issue. |
| QL-13 | Dependência nova exige necessidade que a biblioteca padrão e as atuais não atendam. `uv.lock` entra no mesmo commit. |
| QL-14 | Antes de criar função, procure uma equivalente. Duplicação de regra é proibida; semelhança acidental não justifica abstração. |

## 9. Testes (TS)

| ID | Regra |
| --- | --- |
| TS-01 | Correção começa por um teste que reproduz o defeito e falha. |
| TS-02 | Endpoint cobre sucesso, 422 e cada erro declarado. Se protegido, cobre também 401 e acesso a dado de outro usuário. |
| TS-03 | Nome descreve o esperado: `test_remover_conta_de_outro_usuario_retorna_403`. |
| TS-04 | Um comportamento por teste, em três blocos: preparar, agir, verificar. |
| TS-05 | Verifique o corpo inteiro quando ele for estável e o efeito no banco quando houver escrita. |
| TS-06 | Teste não depende de ordem, `id` fixo, relógio real, rede ou `.env`. Use `respx` para HTTP e `freezegun` para tempo. |
| TS-07 | Fixture compartilhada fica em `tests/conftest.py`. O preparo grava pela sessão, não por outro endpoint. |
| TS-08 | Usuário de teste sai de `UserFactory` (`factory.Factory`). Não use `SQLAlchemyModelFactory`: ela não aguarda o `commit` assíncrono. |
| TS-09 | Teste com banco usa PostgreSQL via `testcontainers`. SQLite é proibido, pois ignora tamanho de texto e trata `LIKE` de outra forma. |
| TS-10 | Contêiner com escopo `session`; tabelas com escopo `function`. A engine de teste usa `NullPool`, porque cada teste tem seu event loop. |
| TS-11 | Teste assíncrono usa `@pytest.mark.asyncio`; fixture assíncrona usa `@pytest_asyncio.fixture`. |
| TS-12 | Variações da mesma regra usam `parametrize`. |
| TS-13 | Não teste FastAPI, Pydantic ou SQLAlchemy; teste o contrato e as regras deste projeto. |
| TS-14 | A cobertura total não cai abaixo do piso em `pyproject.toml`. Cobertura indica o que falta testar, não que o teste é bom. |
| TS-15 | Substituição de dependência usa `app.dependency_overrides`, limpo ao fim da fixture. |

## 10. Contêineres (DK)

| ID | Regra |
| --- | --- |
| DK-01 | Imagens têm versão fixa. `latest` é proibido. |
| DK-02 | O Dockerfile copia `pyproject.toml` e `uv.lock` antes do código e instala com `uv sync --locked --no-dev`. |
| DK-03 | `.dockerignore` exclui `.env`, `.git`, `.venv`, caches e relatórios. |
| DK-04 | `entrypoint.sh` usa `set -e`, aplica as migrações e inicia a API com `exec`. Arquivo com LF e bit de execução no Git. |
| DK-05 | A API depende do banco com `condition: service_healthy`. O `pg_isready` informa usuário e banco. |
| DK-06 | PostgreSQL 18 monta o volume em `/var/lib/postgresql`. |
| DK-07 | Credencial do banco vem do `.env`, não do `compose.yaml`. |
| DK-08 | A API roda com um worker enquanto a trava de requisições ativas for local ao processo. |

## 11. Frontend protegido (FE)

| ID | Regra |
| --- | --- |
| FE-01 | O frontend só muda quando o plano aprovado altera um contrato consumido por ele. |
| FE-02 | Nesse caso, a alteração se limita a `src/services`, `src/types`, `src/hooks` e seus testes. Componente, estilo ou layout exige item próprio no plano. |
| FE-03 | Contrato e cliente mudam no mesmo PR, com a verificação dos dois workspaces. |
| FE-04 | Campo de resposta consumido pelo frontend não é removido nem renomeado sem esse ajuste. |
| FE-05 | Resposta externa continua validada em runtime; `any` não contorna contrato. |
