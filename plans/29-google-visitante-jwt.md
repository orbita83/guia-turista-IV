# Plano: migrar Google e visitante para JWT (issue #29)

**Objetivo:** concluir a migração de autenticação para PostgreSQL e JWT: login Google, modo visitante, restauração para Google, sessão, logout e rotas protegidas passam a usar `users` no banco e JWT no cookie `guia_access_token` (ou header Bearer), removendo `SessionMiddleware` e `itsdangerous`.

**Estado atual (antes da mudança):**

- `/auth/token`, `/auth/refresh_token` e `/usuarios/*` já usam PostgreSQL (`users`) e JWT (`guia_access_token`).
- `/auth/google`, `/auth/visitor`, `/auth/restore-google`, `/auth/logout`, `/auth/session`, `roteiros/*` e `/operacao/telemetria` ainda dependiam de cookie assinado por `SessionMiddleware` / `itsdangerous` e da sessão em memória no `TripStorage`.
- `verify_google_token` validava `aud` e `sub`, sem verificar `iss` nem `email_verified`.
- `PUT /api/v1/usuarios/{id}` ainda não bloqueava contas Google ou visitante no roteador.

**Passos:**

1. **Validação Google e helpers puros:** exigir `iss` (`accounts.google.com` ou `https://accounts.google.com`) e `email_verified` em `services/integrations.py`; transformar `services/sessions.py` em funções puras (`session_timing`, `visitor_remaining_ms`, `storage_user_key`).
2. **Repositório e serviço de autenticação:** adicionar `get_by_google_sub` e `delete_expired_visitors` em `repositories/users.py`; implementar `login_google`, `login_visitor`, `restore_google` e `logout` em `services/auth.py` (com detecção de conflito de e-mail com conta `local` antes do commit, limpeza de visitantes vencidos, vinculação `restores_user_id` e alinhamento dos timestamps do `TokenClaims` aos segundos do JWT).
3. **Dependências e rotas HTTP:** unificar `CurrentUser` e `CurrentAccount` com `get_optional_account` em `dependencies.py`; extrair helper `routers/cookies.py`; migrar `routers/auth.py`, `routers/trips.py` (ponte temporária de chave `TripStorage` até a issue #30), `routers/streaming.py` (mantendo `userId` numérico na telemetria para o frontend e chave `visitante_<id>` nas travas) e `routers/users.py` (`403` em `PUT /api/v1/usuarios/{id}` para não locais); remover `SessionMiddleware`, `itsdangerous` e `_active_sessions`.
4. **Testes e documentação:** adaptar os testes existentes (`test_sessions.py`, `test_migrated_services.py`, `test_streaming.py`, `test_gpx.py`, `test_session_cleanup.py`, `test_history_isolation.py`, `test_http_api.py`), criar `test_auth_google_visitor.py` cobrindo os critérios da issue e atualizar `docs/api/contratos.md`.

**Arquivos:**

- Criar: `app/backend/app/routers/cookies.py`, `app/backend/tests/test_auth_google_visitor.py`, `plans/29-google-visitante-jwt.md`.
- Alterar: `app/backend/pyproject.toml`, `app/backend/uv.lock`, `app/backend/app/main.py`, `app/backend/app/dependencies.py`, `app/backend/app/core/storage.py`, `app/backend/app/repositories/users.py`, `app/backend/app/schemas/auth.py`, `app/backend/app/services/integrations.py`, `app/backend/app/services/sessions.py`, `app/backend/app/services/auth.py`, `app/backend/app/routers/auth.py`, `app/backend/app/routers/tokens.py`, `app/backend/app/routers/users.py`, `app/backend/app/routers/trips.py`, `app/backend/app/routers/streaming.py`, `app/backend/tests/test_sessions.py`, `app/backend/tests/test_migrated_services.py`, `app/backend/tests/test_streaming.py`, `app/backend/tests/test_gpx.py`, `app/backend/tests/test_session_cleanup.py`, `app/backend/tests/test_history_isolation.py`, `app/backend/tests/test_http_api.py`, `docs/api/contratos.md`.

**Contrato HTTP:**

- `POST /api/v1/auth/google`, `POST /api/v1/auth/visitor`, `POST /api/v1/auth/restore-google`: passam a autenticar via cookie `guia_access_token` (`HttpOnly`, `SameSite=Lax`, `Path=/api/v1`); `/google` retorna `409` se o e-mail pertencer a conta `local` e `401` (`WWW-Authenticate: Bearer`) para credencial/emissor/e-mail inválido.
- `GET /api/v1/auth/session`: aceita Bearer ou cookie, expõe `usuario.tipo` em `local | google | visitante`, calcula `session_started_at`, `session_duration_ms` e `visitor_remaining_ms` a partir de `auth_time` e `expires_at`.
- `POST /api/v1/auth/logout`: apaga o cookie `guia_access_token` e remove a conta `visitante` ativa do banco (preservando contas `local` e `google`).
- `PUT /api/v1/usuarios/{id}`: retorna `403` para contas `google` e `visitante`.
- Rotas de `/roteiros/*` e `/operacao/telemetria`: aceitam JWT por Bearer ou cookie.

**Banco:** sem mudança de schema e sem migração (`users` já possui `kind`, `google_sub`, `picture_url`, `expires_at` e `restores_user_id` desde a issue #25).

**Dependências:** remoção de `itsdangerous` do `pyproject.toml` e atualização do `uv.lock`.

**Testes:**

- Validação unitária de Google (`aud`, `iss`, `email_verified`) e funções puras de sessão.
- Integração com PostgreSQL e `freezegun` para ciclo completo Google, conflito `409`, visitante de 2h, limpeza de visitantes vencidos, limite de `exp` no JWT/refresh, restauração para Google, logout, `/auth/session` para os três tipos de conta e `403` em `PUT /usuarios/{id}` para não locais.
- Isolamento de histórico, exportação GPX/JSON, limpeza de visitante em falha de storage e SSE streaming.

**Riscos e decisões registradas:**

- **Q-01 / Ponte de armazenamento:** os ids de usuário em `/roteiros/*` migram para `str(user.id)` (Google/local) e `visitante_<id>` (visitante) no `TripStorage` até a issue #30 migrar viagens para PostgreSQL. Na telemetria SSE, `session.userId` mantém `str(user.id)` para compatibilidade com a SPA (`app/frontend` não alterado).
- **Q-02 / Logout stateless:** não há blocklist de JWT em servidor; tokens `local`/`google` já emitidos valem até o `exp` (30 min), enquanto contas `visitante` são apagadas do PostgreSQL no logout/restauração, invalidando imediatamente qualquer replay do cookie visitante.
- **Q-03 / Emissor e e-mail Google:** `iss` restrito a `accounts.google.com` e `https://accounts.google.com` com `email_verified=true`.
- **Q-04 / Atualização de conta:** somente contas `local` podem alterar nome/e-mail/senha via `PUT /api/v1/usuarios/{id}`.
