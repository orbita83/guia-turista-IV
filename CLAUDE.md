# CLAUDE.md

@AGENTS.md
@RULES.md

Este arquivo contém só o que é específico do Claude Code. As regras do projeto ficam nos arquivos importados acima; não as duplique aqui.

## Contexto sob demanda

Leia antes de agir, não por padrão:

| Tarefa | Leia |
| --- | --- |
| Módulo novo, banco, autenticação, migração de fase | `ARCHITECTURE.md` |
| Endpoint | `docs/api/contratos.md` e `docs/api/erros-e-idempotencia.md` |
| Custos, postos ou altimetria | `docs/api/custos.md`, `postos.md`, `altimetria.md` |
| SSE do guia | `app/backend/app/routers/streaming.py` e `docs/qualidade/medicao-sse.md` |
| Issue, branch, commit, PR | `CONTRIBUTING.md` |

Arquivos grandes, para ler por trecho: `schemas/roteiros.py`, `services/postos_service.py`, `services/custos_service.py`, `services/altimetria_service.py` e `tests/test_http_api.py`.

## Modo de trabalho

- Use o modo de planejamento para produzir o plano de `AGENTS.md`. Sair dele exige a aprovação do desenvolvedor, mesmo com edição automática habilitada.
- Com mais de um passo aprovado, mantenha uma lista de tarefas com os mesmos passos do plano.
- Subagentes servem para busca e revisão. A escrita fica em um único agente, para não gerar edições concorrentes.
- Durante o desenvolvimento, rode o teste afetado. Antes da entrega, rode a bateria inteira.
- Ao compactar o contexto, preserve: plano aprovado, passo atual, arquivos alterados e resultado da última verificação.

## Antes de responder "concluído"

1. `git status --short` e `git diff --stat`: só há arquivos do plano.
2. Releia o diff completo procurando violações de `RULES.md`.
3. Execute a verificação e copie o resultado real para a entrega.

## Configuração local

Preferências pessoais vão em `CLAUDE.local.md` ou `.claude/settings.local.json`, fora do Git. Regra que vale para a equipe entra em `RULES.md` por PR.
