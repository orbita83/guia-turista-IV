# Plano: conteineriza a API com migração automática (issue #31)

**Objetivo:** `docker compose up -d --build` sobe `banco` e `api`, com o esquema migrado e sem passo manual.

**Estado atual:** `app/core/config.py` usava `parents[4]`, que levanta `IndexError` em `/app/app/core/config.py`. O `compose.yaml` só tinha o `banco`, e não havia Dockerfile.

**Passos:**

1. Calcular a raiz do repositório sem índice fixo (`find_repository_root`), com teste que falhava antes.
2. Criar `Dockerfile`, `.dockerignore` e `entrypoint.sh` (`set -e`, `alembic upgrade head`, `exec uvicorn` com um worker), com `*.sh` em LF e bit de execução.
3. Adicionar o serviço `api` ao `compose.yaml`: `env_file`, `DATABASE_URL` para `banco:5432`, porta 8001, `depends_on` com `service_healthy`, healthcheck em `/readyz` e volume `viagens_data` em `/dados` até a #30.
4. Documentar no README e no runbook, e verificar os critérios de aceite.

**Arquivos:** alterar `config.py`, `compose.yaml`, `.gitattributes`, `README.md` e `docs/operacao/execucao-e-runbook.md`. Criar `Dockerfile`, `.dockerignore`, `entrypoint.sh`, o teste de config e este plano.

**Contrato HTTP:** sem mudança.

**Banco:** sem mudança no esquema; a migração passa a rodar na subida.

**Dependências:** nenhuma no Python. Imagens com versão fixa (`python:3.14-slim`, `uv` 0.11.32).

**Testes:** `find_repository_root` em caminho do monorepo e em caminho raso da imagem. Critérios de aceite verificados com Docker.

**Riscos e decisões:** a porta 5433 do banco continua exposta no host. O `SECRET_KEY` de exemplo não é recusado pelo entrypoint.
