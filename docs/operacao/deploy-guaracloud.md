# Deploy na GuaraCloud

Este guia descreve a arquitetura de produção, a configuração dos serviços na GuaraCloud, as variáveis necessárias (sem segredos) e a verificação do conjunto local e remoto.

## Arquitetura

O navegador acessa apenas o serviço público `web` (nginx) via HTTPS; todas as rotas da API, saúde e documentação passam por proxy reverso para o serviço privado `api`, mantendo SPA e API na mesma origem (requisito do cookie `HttpOnly` de autenticação):

```text
navegador → web (nginx, público HTTPS) → api (FastAPI privado, :8001) → PostgreSQL 18 gerenciado
```

Rotas encaminhadas pelo nginx (`app/frontend/nginx.conf.template`):

- `/api/*` (incluindo `/api/v1/roteiros/stream-guia` com `proxy_buffering off` e `proxy_read_timeout 120s`)
- `/healthz` e `/readyz`
- `/docs`, `/redoc` e `/openapi.json`
- Qualquer outra rota cai em `try_files $uri /index.html` para suportar recarregamento na SPA.

Localmente, `docker compose up -d --build` sobe o mesmo fluxo em `http://localhost:8080` (`banco` → `api` → `web`).

## Serviços na GuaraCloud

| Componente | Raiz / Dockerfile | Porta | Exposição | Réplicas | Observação |
| --- | --- | --- | --- | --- | --- |
| Banco | Catálogo gerenciado (PostgreSQL 18) | `5432` | Interna | Gerenciado | Usar a string interna de conexão |
| `api` | Raiz `app/backend`, `Dockerfile` | `8001` | Privada | `1` | Trava de concorrência em memória (`DK-08`) |
| `web` | Raiz `.`, `app/frontend/Dockerfile` | `8080` | Pública (HTTPS) | `1+` | `PORT` injetada pela plataforma |

As contas e as viagens são persistidas no PostgreSQL 18 (após a issue #30), sobrevivendo a novos deploys do serviço `api`. Além disso, o contêiner `web` gera `/etc/nginx/resolver.conf` na subida (`valid=10s`) e resolve `API_URL` dinamicamente a cada requisição, evitando erro `502` se o serviço `api` trocar de IP sem reiniciar `web`.

## Variáveis de ambiente (nomes)

> Nunca registre valores reais, chaves ou senhas neste arquivo.

### Serviço `api`

| Variável | Obrigatória | Finalidade |
| --- | --- | --- |
| `DATABASE_URL` | Sim | String de conexão interna do PostgreSQL 18 gerenciado (`postgresql+psycopg://...`) |
| `SECRET_KEY` | Sim | Chave aleatória nova (32+ bytes) usada na assinatura JWT |
| `ALGORITHM` | Sim | Algoritmo JWT (`HS256`) |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | Sim | Validade do token de acesso em minutos (padrão `30`) |
| `SESSION_COOKIE_SECURE` | Sim | Definir `true` em produção HTTPS |
| `CORS_ORIGINS` | Sim | Origem pública exata com HTTPS (sem barra final) |
| `GOOGLE_CLIENT_ID` | Sim | ID do cliente OAuth Google |
| `GEMINI_API_KEY` | Sim | Chave da API Gemini |
| `OPEN_ELEVATION_API_KEY` | Opcional | Chave reserva de altimetria, se utilizada |
| `OVERPASS_URL` | Opcional | Endpoint Overpass alternativo, se necessário |
| `GEMINI_TIMEOUT_SECONDS` | Opcional | Timeout do stream do guia em segundos |

### Serviço `web`

| Variável | Obrigatória | Finalidade |
| --- | --- | --- |
| `API_URL` | Sim | URL privada do serviço `api` na rede interna (ex.: `http://api:8001`, sem barra no final) |

> **Atenção:** não defina `PORT` manualmente nas variáveis do serviço `web` na GuaraCloud — a plataforma injeta a variável e o template do nginx lê `${PORT}` na subida.

## Google Cloud OAuth

No console do Google Cloud (APIs & Services → Credentials → cliente OAuth):

- Adicionar o endereço público HTTPS do serviço `web` em **Origens JavaScript autorizadas** (*Authorized JavaScript origins*).

## Ambiente provisionado (GuaraCloud)

*Pendente de preenchimento após o provisionamento no painel da GuaraCloud:*

- **Projeto:** `<pendente>`
- **Endereço público (`web`):** `<pendente>`
- **Serviço privado (`api`):** `<pendente>`
- **Banco PostgreSQL 18:** `<pendente>`
- **Branch de deploy:** `development` durante integração; `main` na entrega final.

## Verificação após deploy

1. Abrir a URL pública HTTPS e recarregar em uma rota interna da SPA (sem 404).
2. Validar `GET /healthz`, `GET /readyz` e `GET /docs` respondendo HTTP `200` no domínio público.
3. Confirmar cadastro local, login (local e Google) e criação de roteiro.
4. Confirmar envio incremental do guia em SSE (`/api/v1/roteiros/stream-guia`) chegando fragmento a fragmento.
5. Conferir logs sem exposição de `.env`, tokens, chaves ou senhas.
