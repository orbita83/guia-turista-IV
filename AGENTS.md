# AGENTS.md

Instruções para agentes de IA neste repositório. Valem para o repositório inteiro.

## Projeto

API e SPA de planejamento de viagens pelo Brasil, em monorepo npm com Turborepo.

| Caminho | Conteúdo |
| --- | --- |
| `app/backend` | API FastAPI. Alvo principal do trabalho |
| `app/frontend` | SPA React 19 com TypeScript. Área protegida (`RULES.md`, FE) |
| `docs` | Produto, contratos da API, decisões |
| `scripts` | Demonstração de QA e medição de SSE |

O backend está em migração por fases. `ARCHITECTURE.md` separa o que existe do que é alvo. Nunca presuma que um módulo do alvo já existe: verifique no disco.

## Ordem de leitura

1. Este arquivo.
2. `RULES.md`: regras verificáveis, com ID.
3. `ARCHITECTURE.md`: antes de tocar em módulo, banco, autenticação ou contrato.
4. `docs/api/contratos.md`: antes de alterar um endpoint.
5. `docs/produto/regras-de-negocio.md`: antes de alterar cálculo, sessão ou histórico.
6. `CONTRIBUTING.md`: antes de criar issue, branch, commit ou PR.

Em conflito, vale esta ordem: instrução do desenvolvedor na sessão, `RULES.md`, `ARCHITECTURE.md`, `docs/`. Partes de `docs/` descrevem módulos inexistentes; nesses casos o código é a referência. Aponte o conflito em vez de escolher em silêncio.

## Plano aprovado antes de alterar

Ler, buscar e rodar verificações é livre. Criar, editar ou apagar arquivo exige plano aprovado pelo desenvolvedor.

1. **Investigar.** Leia a issue, o código afetado, quem o chama e os testes dele.
2. **Planejar.** Apresente o plano no formato abaixo e pare.
3. **Aguardar.** Só uma mensagem explícita do desenvolvedor aprovando aquele plano libera a execução. Silêncio, pergunta ou aprovação parcial não liberam o restante.
4. **Executar.** Faça somente o que foi aprovado, um passo por vez.
5. **Verificar.** Rode os comandos da seção Comandos.
6. **Relatar.** Use o formato da seção Entrega.

Se a execução exigir algo fora do plano (outro arquivo de produção, dependência, migração, mudança de contrato), pare, apresente a emenda e aguarde nova aprovação.

```markdown
## Plano: <título> (issue #<n>)

**Objetivo:** <resultado observável>
**Estado atual:** <o que o código faz hoje, com arquivo:linha>
**Passos:** <lista numerada; cada passo termina com os testes verdes>
**Arquivos:** <criar, alterar e remover>
**Contrato HTTP:** <sem mudança | antes e depois: rota, corpo, status>
**Banco:** <sem mudança | tabelas, constraints, migração e downgrade>
**Dependências:** <nenhuma | pacote e motivo>
**Testes:** <casos de sucesso, erro e autorização>
**Riscos e dúvidas:** <decisões que são do desenvolvedor>
```

O tamanho do plano acompanha o da mudança: uma correção de uma linha cabe em três linhas de plano.

## Comandos

Execute em `app/backend`. A presença de `pyproject.toml` indica qual coluna usar.

| Ação | Sem `pyproject.toml` (atual) | Com `pyproject.toml` (fase 1 concluída) |
| --- | --- | --- |
| Instalar | automático no `uv run` | `uv sync` |
| Rodar a API (8001) | `npm run dev` | `uv run task run` |
| Formatar | não configurado | `uv run task format` |
| Lint | `npm run lint` | `uv run task lint` |
| Lint e tipos | `npm run check` | `uv run task lint` e `uv run task typecheck` |
| Testes | `npm test` | `uv run task test` |
| Um teste | `npm test -- -k <nome>` | `uv run pytest -k <nome>` |
| Migrar o banco | não se aplica | `uv run alembic upgrade head` (a partir da fase 3) |

Frontend, a partir da raiz: `npm run check --workspace @guia/frontend` e `npm test --workspace @guia/frontend`.

Linha de base do backend: 422 testes aprovados, 91,6% de cobertura, Ruff e mypy sem erros. Nenhuma mudança pode piorar esses números.

## Limites

Nunca, mesmo com plano aprovado:

- ler, imprimir ou versionar `.env`, chaves ou tokens;
- enfraquecer, pular ou apagar teste para a bateria passar;
- silenciar Ruff ou mypy sem corrigir a causa (`RULES.md`, QL-05);
- editar migração que já chegou a `development`;
- chamar provedor externo real em teste;
- usar `git push --force`, `git reset --hard` ou `--no-verify`.

Somente com pedido explícito do desenvolvedor: commit, push, abertura ou merge de PR, instalação de dependência, remoção de volume ou de banco.

Branches, commits e PRs devem ter a branch `development` como base e destino (trabalhando em branch própria criada a partir dela, nunca na `main`), salvo solicitação explícita do desenvolvedor.

## Ao encontrar um problema

- **Teste vermelho antes da sua mudança:** relate e pare. Não misture a correção com a tarefa.
- **Defeito fora do escopo:** registre na entrega como sugestão de issue. Não corrija junto.
- **Duas tentativas falhas para o mesmo erro:** pare e apresente a evidência, as hipóteses e o que já foi descartado.
- **Regra de negócio ausente ou ambígua:** pergunte. Não invente valor, limite ou texto de contrato.

## Entrega

```markdown
**Feito:** <o que mudou, por arquivo>
**Verificação:** <comando e resultado real, com número de testes>
**Contrato e banco:** <mudanças ou "sem mudança">
**Não verificado:** <o que não foi possível executar e por quê>
**Pendências:** <sugestões de issue>
**Commit sugerido:** tipo(escopo): título
```

Só declare um comando como aprovado se ele foi executado depois da última alteração.

## Pronto

- [ ] Tudo o que foi alterado está no plano aprovado.
- [ ] Lint, tipos e testes passam.
- [ ] A saída dos testes não contém `never awaited`.
- [ ] Comportamento novo ou corrigido tem teste que falha sem a mudança.
- [ ] Contrato alterado está em `docs/api/contratos.md` e no cliente do frontend.
- [ ] Model alterado tem migração revisada, com `upgrade` e `downgrade` executados.
- [ ] O diff não contém segredo, código morto, `print` ou arquivo gerado.
