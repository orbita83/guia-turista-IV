# Plano: publica o sistema na GuaraCloud (issue #35)

**Objetivo:** servir a SPA React e a API FastAPI atrás de um mesmo endereço com nginx (`navegador → web → api → PostgreSQL`), tanto na GuaraCloud (HTTPS) quanto localmente com `docker compose up -d --build` em `http://localhost:8080`, com suporte a proxies reversos e streaming SSE sem acúmulo.

**Estado atual (antes da mudança):**

- `compose.yaml` já define `banco` (`postgres:18`) e `api` (`8001`, healthcheck `/readyz`), ainda sem o serviço `web`.
- `app/backend/entrypoint.sh` inicia o Uvicorn sem `--proxy-headers --forwarded-allow-ips='*'`.
- Já prontos em `development`: escape de `%` no Alembic (`migrations/env.py`), `prepare_threshold: None` na engine (`app/core/database.py`), `session_cookie_secure` em `Settings` e base relativa `/api/v1` no cliente SPA (`app/frontend/src/config.ts`).
- Faltam `.dockerignore` na raiz, `app/frontend/Dockerfile`, `app/frontend/nginx.conf.template`, serviço `web` no `compose.yaml`, documentação das variáveis `SESSION_COOKIE_SECURE` e `CORS_ORIGINS` em `.env.example` e `docs/operacao/deploy-guaracloud.md`.

**Passos:**

1. Criar branch `feat/publica-guaracloud` a partir de `development` atualizada.
2. Criar `.dockerignore` na raiz (`DK-03`) e `app/frontend/nginx.conf.template` com `map $http_x_forwarded_proto`, `listen ${PORT}`, proxy reverso para `/api/`, `/healthz`, `/readyz`, `/docs`, `/redoc` e `/openapi.json` (`proxy_buffering off`, `proxy_read_timeout 120s`) e fallback SPA (`try_files $uri /index.html`).
3. Criar `app/frontend/Dockerfile` em dois estágios com imagens de versão fixa (`node:22.23.4-alpine` alinhada a `.node-version` e `nginx:1.27.5-alpine`), buildando o workspace `@guia/frontend` a partir da raiz do monorepo.
4. Atualizar `app/backend/entrypoint.sh` com `--proxy-headers --forwarded-allow-ips='*'`, adicionar o serviço `web` ao `compose.yaml` (`8080:8080`, `PORT=8080`, `API_URL=http://api:8001`, `depends_on: api: service_healthy`) e documentar `SESSION_COOKIE_SECURE` e `CORS_ORIGINS` em `.env.example` (`SE-12`).
5. Criar `docs/operacao/deploy-guaracloud.md` e este plano, e verificar `npm run check`, `npm run build` e o stack completo com `docker compose up -d --build`.

**Arquivos:**

- Criar: `.dockerignore`, `app/frontend/Dockerfile`, `app/frontend/nginx.conf.template`, `docs/operacao/deploy-guaracloud.md`, `plans/35-publica-guaracloud.md`.
- Alterar: `compose.yaml`, `app/backend/entrypoint.sh`, `.env.example`.

**Contrato HTTP:** sem mudança.

**Banco:** sem mudança e sem migração.

**Dependências:** imagens Docker de versão fixa (`node:22.23.4-alpine` e `nginx:1.27.5-alpine`); nenhuma dependência npm ou Python nova.

**Testes:** `npm run check`, `npm run build`, subida de `docker compose up -d --build`, validação de `http://localhost:8080/` e rota SPA, `/healthz`, `/readyz`, `/docs`, `/openapi.json` e cabeçalhos `X-Forwarded-Proto: https` via proxy nginx → Uvicorn.

**Riscos e decisões:**

- Provisionamento de serviços/PostgreSQL 18 na GuaraCloud e cadastro da URL pública no Google Cloud OAuth são passos manuais externos ao repositório.
- O serviço `web` não recebe `.env` no `compose.yaml`, garantindo que segredos da API não entrem no ambiente ou na imagem estática do nginx.

## Emenda aprovada (revisão PR #61)

- **DNS dinâmico no nginx:** adicionado `app/frontend/15-dns-resolver.sh` (executado em `/docker-entrypoint.d/` antes do `20-envsubst-on-templates.sh`) para ler os `nameserver` de `/etc/resolv.conf` e gerar `resolver ... valid=10s;` em `/etc/nginx/resolver.conf`; `app/frontend/nginx.conf.template` passa a incluir esse arquivo e usar `set $api_upstream "${API_URL}";` com `proxy_pass $api_upstream;` para re-resolver o hostname `api` quando o contêiner/serviço trocar de IP sem reiniciar `web`.
- **Sincronização com `development`:** branch atualizada com os PRs `#60` e `#62`, alinhando `compose.yaml` e removendo a ressalva obsoleta sobre `viagens.json` em `docs/operacao/deploy-guaracloud.md`.
