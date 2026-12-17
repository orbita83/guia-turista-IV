# Guia do Turista Inteligente

Planejamento de viagens pelo Brasil: rota, custos, clima, atrativos e um guia gerado por IA, transmitido aos poucos.

**No ar:** <https://web-18311e-meu-projeto-8fde.guaracloud.com> · **Versão:** `v4.0.0`

## O que dá para fazer

- Criar conta com e-mail e senha, entrar com Google ou como visitante (2 horas).
- Planejar uma viagem entre duas cidades, com perfil, duração, passageiros e veículo (combustão ou elétrico).
- Ver o traçado no mapa, o relevo, as paradas e o rateio de custos.
- Receber o guia do destino por SSE e marcar atrativos visitados.
- Reabrir viagens salvas, excluir e exportar a rota em GPX.

## Arquitetura

```text
navegador → web (nginx + SPA React) → api (FastAPI) → PostgreSQL 18
                                          └→ Open-Meteo, OSRM, Open-Elevation, Overpass, Gemini
```

| Parte | Tecnologia |
| --- | --- |
| `app/backend` | Python 3.14, FastAPI, SQLAlchemy assíncrono, Alembic, JWT, Argon2 |
| `app/frontend` | React 19, TypeScript, Vite+, Leaflet |
| Monorepo | npm workspaces com Turborepo |
| Publicação | Docker e GuaraCloud |

Quando um provedor externo falha, o planejamento continua e o campo afetado é marcado como indisponível.

## Como executar

```bash
git clone https://github.com/orbita83/guia-turista-IV.git
cd guia-turista-IV
cp .env.example .env
```

No `.env`, troque:

- `SECRET_KEY`: gere com `python -c "import secrets; print(secrets.token_hex(32))"`.
- `POSTGRES_PASSWORD`: só letras e números, repetida em `DATABASE_URL`.
- `GEMINI_API_KEY`: opcional; sem ela o guia é genérico.
- `GOOGLE_CLIENT_ID`: o do seu projeto OAuth, para o login Google.

### Com Docker

```bash
docker compose up -d --build
```

Site em <http://localhost:8080> e documentação da API em <http://localhost:8080/docs>. A migração roda sozinha.

### Em desenvolvimento

Requer Node.js (versão em `.node-version`), npm e [uv](https://docs.astral.sh/uv/).

```bash
docker compose up -d banco
cd app/backend
uv sync
uv run alembic upgrade head
cd ../..
npm install
npm run dev
```

SPA em <http://localhost:5173>, API em <http://localhost:8001>.

## API

| Grupo | Rotas |
| --- | --- |
| Contas | `/api/v1/usuarios/`, `/api/v1/usuarios/me`, `/api/v1/usuarios/{id}` |
| Acesso | `/api/v1/auth/token`, `/refresh_token`, `/google`, `/visitor`, `/session`, `/logout` |
| Viagens | `/api/v1/roteiros/planejar`, `/minhas-viagens`, `/{id}`, `/{id}/visitas`, `/{id}/exportar/gpx` |
| Guia | `/api/v1/roteiros/stream-guia` (SSE) |
| Operação | `/healthz`, `/readyz`, `/metrics` |

A autenticação aceita cookie `HttpOnly` (SPA) ou `Authorization: Bearer` (Swagger e outros clientes). Entradas, saídas e erros estão em [`docs/api/contratos.md`](docs/api/contratos.md).

## Verificação

```bash
npm run check
npm test
npm run build
```

No backend, `uv run task test` executa lint, tipos, testes e cobertura. Os testes usam PostgreSQL em contêiner, então o Docker precisa estar aberto. Provedores externos são simulados.

## Documentação

- [Índice da documentação](docs/README.md)
- [Arquitetura](ARCHITECTURE.md) e [regras do código](RULES.md)
- [Como contribuir](CONTRIBUTING.md)
- [Execução e runbook](docs/operacao/execucao-e-runbook.md)
- [Publicação na GuaraCloud](docs/operacao/deploy-guaracloud.md)
- [Evidências de QA](docs/qualidade/evidencias-qa.md)
