# Plano: documenta a API no Swagger e no ReDoc (issue #33)

**Objetivo:** abrir `/docs` e conseguir cadastrar, autorizar, planejar, listar e excluir só pelo navegador, com cada rota explicada e exemplos que a API aceita.

**Estado atual:** `FastAPI(...)` sem descrição nem `openapi_tags`; as 23 rotas com resumo automático em inglês; 7 rotas sem descrição; erros faltando (`planejar` 503, `stream-guia` 401 e 409, `/readyz` 503, `telemetria` 401); só `TripCreateRequest` com exemplo.

**Passos:**

1. Descrição, versão `4.0.0` e `openapi_tags` em `FastAPI(...)`.
2. `summary` em português em todas as rotas, descrição nas que não têm e os erros que faltavam em `responses`.
3. Eventos SSE descritos na rota `stream-guia`, com exemplo de `text/event-stream`.
4. Descrição nos schemas sem docstring e exemplos nas entradas e nas saídas principais.
5. Teste `tests/api/test_openapi.py`: resumo e tag em toda rota, 401 em toda rota protegida, `tokenUrl` existente, eventos SSE descritos e exemplos de entrada aceitos.
6. Seção "Documentação interativa" em `docs/api/contratos.md`.
7. Suíte inteira e roteiro manual pelo `/docs`.

**Arquivos:** `app/main.py`, `app/routers/{auth,tokens,users,trips,streaming}.py`, `app/schemas/{auth,users,streaming,trips}.py`, `tests/api/test_openapi.py` e `docs/api/contratos.md`.

**Contrato HTTP:** sem mudança. Caminhos, campos, status e `operationId` iguais; mudam só textos e exemplos.
**Banco:** sem mudança.
**Dependências:** nenhuma.

**Riscos:** a #46 e a #47 mexem em `trips.py`; aqui mudam só decoradores e docstrings, então o conflito é pequeno.
