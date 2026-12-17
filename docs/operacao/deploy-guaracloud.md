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

As contas e as viagens são persistidas no PostgreSQL 18 (após a issue #30), sobrevivendo a novos deploys do serviço `api`. Além disso, o contêiner `web` executa sem privilégios de `root` (`USER 101`, gravando arquivos temporários apenas em `/tmp/nginx`), expande automaticamente nomes curtos de serviço interno com o domínio `search` do `/etc/resolv.conf` em `15-dns-resolver.sh` e resolve `API_URL` dinamicamente a cada requisição (`valid=10s`), evitando erro `502` no Kubernetes/GuaraCloud ou quando o serviço `api` troca de IP sem reiniciar `web`.

A API também habilita `GZipMiddleware` (`minimum_size=1024`, excluindo `text/event-stream` por padrão no Starlette) para reduzir payloads JSON grandes (como `/openapi.json`, planejamento e histórico) já no trecho interno `api → web` sem afetar o streaming SSE.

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

- **Projeto:** `Guia Inteligente IV` (slug `meu-projeto-8fde`, região `br-gru`, namespace `proj-meu-projeto-8fde-9f30d82e`)
- **Endereço público (`Web` / `web-18311e`):** `https://web-18311e-meu-projeto-8fde.guaracloud.com` (raiz `/`, Dockerfile `app/frontend/Dockerfile`, porta `8080`, HTTPS público, variável `API_URL` sem `PORT`)
- **Serviço privado (`Minha API` / `minha-api-23d7ec`):** `minha-api-23d7ec:8001` (raiz `/app/backend`, `Dockerfile`, porta `8001`, `1` réplica conforme `DK-08`, endpoint público desativado)
- **Banco PostgreSQL 18 (`meu-postgres` / `meu-postgres-f5d1a7`):** PostgreSQL 18 gerenciado (`managed-18`, CNPG), privado em `meu-postgres-f5d1a7:5432`
- **Branch de deploy:** `development` durante integração (`auto_deploy: true`); `main` na entrega final.

## Diagnóstico de rede interna na GuaraCloud (issue #66)

Em `17/12/2026`, entre `08:35Z–08:51Z` e `09:50Z–10:01Z`, respostas maiores que ~16 KB vindas da `Minha API` (`/openapi.json` de 28 KB, `POST /api/v1/roteiros/planejar` e `GET /api/v1/roteiros/minhas-viagens`) falharam no proxy do `Web` com `upstream timed out (110: Operation timed out) while reading upstream` em `http://10.128.10.39:8001`, mesmo com a API encerrando as requisições com `200 OK` imediatamente e o mesmo conjunto funcionando localmente em menos de `0,2 s`.

Diagnóstico executado com a CLI da GuaraCloud nos mesmos pods em execução (`svc-8e42b63f-64d47b7c55-hgbks` e `svc-607162ba-649cbcbd8-w6lhj`, commit `18f4f0d`):

- `guara proxy` direto para `Minha API` (`:8001`): `28.086` bytes inteiros em `0,44s – 0,51s` (3/3).
- `guara proxy` direto para `Web` (`:8080`): `28.086` bytes inteiros em `0,43s – 0,46s` (2/2).
- `curl` no endereço público HTTPS após `10:46Z` (sem reinício dos pods): `28.086` bytes em `0,21s – 0,48s` (13/13 sem gzip) e `6.088` bytes em `0,19s – 0,24s` (5/5 com `--compressed`).

**Causa e mitigações adotadas:**

1. Intermitência na rede interna pod-a-pod da plataforma GuaraCloud (comprovada pela normalização nos mesmos pods sem redeploy), reportável ao suporte da plataforma com os horários e pods acima.
2. Redução de `worker_processes` do nginx para `2` e isolamento de `proxy_buffering off` apenas em `/api/v1/roteiros/stream-guia` (mantendo buffering normal nas demais rotas).
3. Ativação preventiva de `GZipMiddleware` na API (`minimum_size=1024`, sem comprimir `text/event-stream`) para trafegar respostas JSON comprimidas já no trecho interno `api → web` (`/openapi.json` cai de ~28 KB para ~6 KB).

## Verificação após deploy

1. Abrir a URL pública HTTPS e recarregar em uma rota interna da SPA (sem 404).
2. Validar `GET /healthz`, `GET /readyz` e `GET /docs` respondendo HTTP `200` no domínio público.
3. Confirmar cadastro local, login (local e Google) e criação de roteiro.
4. Confirmar envio incremental do guia em SSE (`/api/v1/roteiros/stream-guia`) chegando fragmento a fragmento.
5. Conferir logs sem exposição de `.env`, tokens, chaves ou senhas.
