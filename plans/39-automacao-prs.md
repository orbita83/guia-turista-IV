## Plano: Automatiza labels, responsável e revisores nos PRs (issue #39)

**Objetivo:** todo PR para `development` ou `main` recebe labels, fica atribuído ao autor e pede revisão aos outros integrantes.

**Estado atual:** o repositório não tem `.github/`. O GitHub Actions está habilitado.

**Passos:**

1. Criar a issue e a branch a partir de `development`.
2. Criar `.github/CODEOWNERS` com os cinco integrantes, para o pedido de revisão.
3. Criar `.github/workflows/pr-automation.yml`: responsável, label do tipo pelo título e labels de área com `actions/labeler@v7`.
4. Criar `.github/labeler.yml` com as áreas.
5. Criar a label `frontend`.
6. Salvar o plano, fazer commit, push, abrir o PR e conferir a execução do workflow.

**Arquivos:** criar os três de `.github/` e este plano.

**Contrato HTTP:** sem mudança.

**Banco:** sem mudança.

**Dependências:** nenhuma no projeto.

**Testes:** execução do workflow no próprio PR, conferindo labels e responsável.

**Riscos e dúvidas:** a revisão automática só vale depois que o `CODEOWNERS` chegar à `development`; cada PR notifica quatro pessoas; PR de fork não é processado.

### Emenda: fechamento de issues

Pedida pelo desenvolvedor depois do plano aprovado: criar `.github/workflows/issue-closer.yml`, que fecha no merge em `development` as issues citadas com palavra de fechamento na descrição do PR, e atualizar a seção 7 do `CONTRIBUTING.md`.
