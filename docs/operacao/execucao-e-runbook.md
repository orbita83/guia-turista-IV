# Execução e runbook local

> **Estado:** endpoints e comandos são de **Fonte**; diagnóstico é **Derivado**.

## Subida local

Execute os dois workspaces pela raiz do monorepo:

```bash
npm install
npm run dev
```

Os processos também podem ser iniciados separadamente:

### Terminal 1 — backend

```bash
npm run dev --workspace @guia/backend
```

### Terminal 2 — frontend

```bash
npm run dev --workspace @guia/frontend
```

O script do frontend executa Vite+; o script do backend executa `uv run task run`.

## Subida com Docker

Com o `.env` configurado (`SECRET_KEY` de 32 caracteres ou mais e as variáveis `POSTGRES_*`), a raiz do monorepo sobe banco, API e site juntos. A migração roda sozinha antes da API; se ela falhar, a API não sobe.

```bash
docker compose up -d --build   # sobe banco, API e site, com o esquema migrado
docker compose ps              # banco e API ficam "healthy"; o site fica em :8080
docker compose logs -f api     # acompanha a migração e as requisições
docker compose stop            # para sem apagar dados
docker compose down            # remove os contêineres e mantém os volumes
docker compose down -v         # apaga também o banco e as viagens (irreversível)
```

A API fica em `http://localhost:8001` (`/healthz`, `/readyz`, `/docs`). A SPA em `npm run dev --workspace @guia/frontend` usa essa API pelo proxy do Vite. O `.env` não entra na imagem: as variáveis chegam pelo `env_file` do Compose, e `DATABASE_URL` aponta para `banco:5432`.

Observações:

- `POSTGRES_PASSWORD` deve ser alfanumérica: o Compose a monta dentro da `DATABASE_URL` sem codificação de URL.
- Se a migração falhar, a API não sobe e o serviço aparece como `Restarting`; a causa está em `docker compose logs api`.
- A porta 8001 é a mesma do `npm run dev` do backend: use um ou outro.
- `docker compose stop api` deve terminar com código 0. Durante a migração o SIGTERM só é tratado depois dela; se demorar, o Docker mata o contêiner (137) após 10 s.

As viagens ficam no PostgreSQL, no volume `postgres_data`, e sobrevivem ao `docker compose down`. O arquivo `viagens.json` antigo não é mais lido nem importado; o volume `viagens_data` das versões anteriores pode ser removido com `docker volume rm`.

## Verificação rápida

1. Abrir `http://localhost:8001/healthz` e confirmar processo vivo.
2. Abrir `http://localhost:8001/readyz` e confirmar prontidão.
3. Abrir `http://localhost:8001/docs` e conferir rotas carregadas.
4. Abrir `http://localhost:5173` e executar planejamento mínimo.
5. Conferir `X-Process-Time`, `X-Request-ID` e os fluxos existentes de histórico e exportação JSON.

## Testes e análise estática

```bash
npm run check
npm test
npm run build
```

Só o backend, em `app/backend`:

```bash
uv sync
uv run task test
```

`task test` roda lint, tipos, testes e cobertura mínima de 91%. Para um teste: `uv run pytest -k <nome>`.

## Diagnóstico

| Sintoma | Verificação | Ação provável |
| --- | --- | --- |
| `vp` não encontrado | dependências e `node_modules/.bin` | executar `npm install` e usar scripts npm ou `npm exec -- vp` |
| SPA não chama API | URL configurada e console/rede | corrigir URL/CORS |
| Login Google falha | Client ID e origem autorizada | revisar configuração OAuth |
| Guia não inicia | chave Gemini, logs e circuit breaker | corrigir segredo ou aguardar recuperação |
| Rota/clima degradado | resposta de fallback e logs do backend | conferir disponibilidade dos provedores |
| `409` persistente | conjunto de requisições ativas e bloco `finally` | confirmar liberação do lock |
| Histórico incorreto | cookie de sessão e arquivo de storage | verificar isolamento por usuário |
| `422` | corpo e erros do Pydantic | corrigir campos/UF do payload |

## Encerramento

- Interromper o servidor Vite iniciado por Vite+ e o Uvicorn com `Ctrl+C`.
- Confirmar que o `lifespan` encerrou o pool HTTP.
- Não remover arquivo de dados persistentes sem backup/intenção explícita.

## Prontidão para outros ambientes

Antes de homologação/produção, definir:

- processo de build e publicação;
- servidor/proxy e domínios da API;
- HTTPS, domínios e CORS;
- secrets manager;
- SLO, alertas, backup e recuperação;
- trava de requisições ativas compartilhada, se houver múltiplas instâncias (DK-08).

Referência da organização do repositório: [ADR-002 — Monorepo com Turborepo](../arquitetura/decisoes/ADR-002-monorepo-com-turborepo.md).

Fonte: [Backend FastAPI](../modulo-guia-turista-inteligente.md#51-backend-fastapi) e [Frontend React](../modulo-guia-turista-inteligente.md#52-frontend-react).

