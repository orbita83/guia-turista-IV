# Plano: deixa a lista de viagens leve (issue #46)

**Aprovação:** pedido do desenvolvedor na sessão de 17/12/2026 para concluir as issues abertas. O plano foi registrado junto da entrega.

**Objetivo:** `GET /roteiros/minhas-viagens` sem traçado nem relevo, e viagem completa carregada só ao abrir.

**Passos:**

1. Paginar a lista (`offset`, `limit`) e retirar `rotas`, `geometria`, `alternativas`, `altimetria` e `perfilElevacao`.
2. Criar `GET /roteiros/{trip_id}`, filtrado por usuário, com 404 para viagem alheia.
3. Na SPA, carregar a viagem ao selecionar e confirmar a gravação pela rota nova.
4. Atualizar `docs/api/contratos.md`.

**Contrato HTTP:** lista reduzida e paginada; rota nova. A exportação `/minhas-viagens/json` não muda.
**Banco:** sem mudança. **Dependências:** nenhuma.
**Risco:** sem internet, a SPA abre apenas as viagens já carregadas na sessão.
