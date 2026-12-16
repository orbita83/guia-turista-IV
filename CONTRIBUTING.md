# CONTRIBUTING.md

Guia para quem desenvolve o projeto, com ou sem agente de IA. O código segue `RULES.md`; o desenho e as fases estão em `ARCHITECTURE.md`.

## 1. Ambiente

Requisitos: Git, Node.js (versão em `.node-version`), npm e [uv](https://docs.astral.sh/uv/). A partir da fase 3, também Docker aberto, inclusive para rodar os testes.

```bash
git clone https://github.com/orbita83/guia-turista-IV.git
cd guia-turista-IV
npm install
cp .env.example .env
npm run dev
```

SPA em `http://localhost:5173`. API em `http://localhost:8001`, com documentação em `/docs`.

Preencha `SECRET_KEY` com o resultado de:

```bash
python -c "import secrets; print(secrets.token_hex(32))"
```

A partir da fase 3, antes de rodar a API e depois de cada `git pull`:

```bash
docker compose up -d banco
cd app/backend
uv sync
uv run alembic upgrade head
```

## 2. Fluxo

```text
issue → branch → plano aprovado → commits → PR para development → revisão → merge
                                             development → main na entrega
```

1. Escolha ou crie uma issue e atribua a si.
2. Crie a branch a partir de `development` atualizada.
3. Escreva o plano, ou peça-o ao agente, e registre a versão aprovada em [`plans/`](plans/README.md), com o link na issue.
4. Implemente em commits pequenos.
5. Rode a verificação completa.
6. Abra o PR para `development` e peça revisão.
7. Depois do merge, apague a branch.

`main` e `development` não recebem commit direto.

## 3. Issues

Título: `[TIPO] Título da issue`, começando com verbo no presente.

| Tipo | Uso | Exemplo |
| --- | --- | --- |
| `[FEATURE]` | Capacidade nova | `[FEATURE] Adiciona cadastro com e-mail e senha` |
| `[BUG]` | Comportamento incorreto | `[BUG] Corrige erro 500 com token vencido` |
| `[REFACTOR]` | Estrutura, sem mudar comportamento | `[REFACTOR] Extrai consultas para repositories` |
| `[TEST]` | Cobertura ou infraestrutura de teste | `[TEST] Cobre exclusão de conta de outro usuário` |
| `[DOCS]` | Documentação | `[DOCS] Atualiza contratos de autenticação` |
| `[CHORE]` | Ferramentas, dependências, contêiner | `[CHORE] Cria pyproject.toml com uv e Ruff` |

```markdown
## Contexto
<situação atual e quem é afetado>

## Resultado esperado
<o que passa a acontecer>

## Critérios de aceite
- [ ] <condição verificável>

## Fora do escopo
<o que não será feito aqui>

## Referências
<fase, regra de negócio, dívida D-xx, questão Q-xx, issue relacionada>
```

Em `[BUG]`, acrescente passos para reproduzir, resultado obtido e `X-Request-ID`, se houver. Remova tokens, e-mails e chaves.

Uma issue gera um PR. Se precisar de mais de um, divida.

## 4. Branches

Formato: `tipo/numero-descricao-curta`, em minúsculas e sem acento.

```bash
git switch development
git pull
git switch -c feat/52-cadastro-usuario
```

O tipo é o mesmo do commit principal: `feat/52-cadastro-usuario`, `fix/61-token-vencido`, `refactor/48-repositories`.

## 5. Commits

Formato: `tipo(escopo): título do commit`

```text
feat(model): adiciona model de usuário
fix(auth): retorna 401 para token vencido
refactor(router): move schema de visita para schemas
test(service): cobre rateio com oito passageiros
chore(deps): adiciona SQLAlchemy assíncrono
```

- Título em português, em minúscula, verbo no presente, sem ponto final, com até 72 caracteres no total.
- Tipo e escopo são obrigatórios.
- Um commit contém uma mudança e deixa os testes verdes. Formatação automática vai em commit separado.
- Corpo opcional, para explicar o motivo. Rodapé: `Refs #52`.
- Mudança incompatível leva `!` e o rodapé `BREAKING CHANGE:` com o ajuste necessário.

```text
feat(auth)!: substitui cookie de sessão por JWT

BREAKING CHANGE: rotas protegidas exigem o cabeçalho Authorization: Bearer.
Refs #57
```

| Tipo | Uso |
| --- | --- |
| `feat` | Funcionalidade ou endpoint novo |
| `fix` | Correção de defeito |
| `refactor` | Estrutura, sem mudar comportamento |
| `perf` | Desempenho medido |
| `test` | Somente testes |
| `docs` | Somente documentação |
| `style` | Somente formatação |
| `build` | Dockerfile, Compose e empacotamento |
| `ci` | Automação do repositório |
| `chore` | Ferramentas e dependências |
| `revert` | Reversão de commit |

| Escopo | Área |
| --- | --- |
| `router`, `schema`, `service`, `repository`, `model` | camada do backend |
| `auth`, `viagens`, `guia`, `custos`, `altimetria`, `postos`, `telemetria` | domínio, quando a mudança cruza camadas |
| `db`, `migration`, `core`, `config` | infraestrutura da aplicação |
| `docker`, `deps`, `repo` | execução, dependências e repositório |
| `frontend` | SPA |
| `harness` | arquivos de instrução para agentes |

Use o escopo mais específico. Para outro escopo, atualize esta tabela no mesmo PR.

## 6. Verificação

Antes do PR, com a fase 1 concluída:

```bash
cd app/backend
uv run task format
uv run task test
```

`task test` executa lint, tipos, testes e cobertura. Até a fase 1, use `npm run check` e `npm test` na raiz.

| Mudou | Verifique também |
| --- | --- |
| Model | `alembic upgrade head`, `downgrade -1`, `upgrade head` e `alembic check` |
| Código assíncrono | `uv run pytest -o addopts=""`, sem `never awaited` |
| Contrato HTTP | `docs/api/contratos.md` e, na raiz, `npm run check` e `npm test` |
| Docker | `docker compose up -d --build` a partir de um volume novo |
| Código que usa o banco, no Windows | Um cadastro pelo `/docs` com a API rodando |

Confira também `git status`: o `.env` não pode aparecer.

## 7. Pull request

O título segue o formato de commit. O destino é `development`.

```markdown
## O que muda
<resumo>

Closes #<issue>

## Plano
<link para o plano aprovado na issue e desvios aprovados>

## Contrato e banco
<sem mudança | rotas, status, migração>

## Verificação
<comandos e resultados>

## Para revisar com atenção
<pontos de risco>

- [ ] O diff contém só o que está na issue
- [ ] Lint, tipos e testes passam
- [ ] Há teste para cada comportamento novo ou corrigido
- [ ] Contrato, migração e `.env.example` estão atualizados, se aplicável
- [ ] Li todo o código, inclusive o gerado por IA, e sei explicá-lo
```

- Mantenha o PR pequeno: até cerca de 400 linhas, sem contar lockfile, migração e formatação.
- É necessária uma aprovação de quem não escreveu o código.
- Use merge commit, para preservar o histórico dos passos.
- No merge em `development`, um workflow fecha as issues citadas na descrição com `Closes #<issue>`, `Fixes` ou `Resolves`. Repita a palavra para cada issue.

### Quem revisa

1. O resultado atende aos critérios da issue?
2. Cada camada faz só o seu papel? (AR)
3. Um usuário consegue ler ou alterar dado de outro? (SE-07, DB-16)
4. Há espera sem `await`, transação aberta durante chamada externa ou bloqueio do event loop? (AS, DB-11)
5. O teste falharia sem a mudança?

Cite o ID da regra no comentário. Diferencie `bloqueia:` de `sugestão:`.

## 8. Conflitos

Atualize a branch antes de pedir revisão:

```bash
git fetch origin
git merge origin/development
```

- **`uv.lock`:** resolva o `pyproject.toml`, use a versão de `development` do lock e rode `uv lock`.
- **Migrações com duas `heads`:** apague a sua migração ainda não integrada, atualize a branch e gere-a de novo (MG-07).

## 9. Trabalho com agentes de IA

- Entregue ao agente a issue e os critérios de aceite, não só o título.
- Leia o plano antes de aprovar. A aprovação vale apenas para aquele plano.
- Quem abre o PR responde pelo código, tenha sido escrito por quem for.
- Não cole `.env`, token ou dado pessoal na conversa.
- Erro recorrente do agente vira regra em `RULES.md`, por PR com o escopo `harness`.

## 10. Entrega em `main`

1. Congele `development` para novas funcionalidades.
2. Rode a verificação completa a partir de um clone limpo.
3. Abra o PR de `development` para `main` com a lista de issues entregues.
4. Após o merge, crie a tag `vX.Y.Z`.
