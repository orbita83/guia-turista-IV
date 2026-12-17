#!/bin/sh
# Aplica as migrações e inicia a API. Se a migração falhar, a API não sobe.
set -e

alembic upgrade head

# Um worker: a trava de requisições ativas é local ao processo (DK-08).
exec uvicorn app.main:app --host 0.0.0.0 --port 8001 --workers 1 --proxy-headers --forwarded-allow-ips='*'
