## Plano: Cadastro, login e renovação de sessão na SPA (issue #32)

**Objetivo:** Permitir na SPA o cadastro de conta local, o login com e-mail e senha, a exibição correta da sessão no cabeçalho/telemetria e a renovação automática do cookie de sessão antes do vencimento, com retorno à entrada e aviso em `401`.
**Estado atual:** A SPA aceitava apenas `'google'` e `'visitante'` (`app/frontend/src/types/domain.ts:3`, `app/frontend/src/components/Header.tsx:50-136`, `app/frontend/src/components/SessionHeader.tsx:111-163`), `api.ts` forçava JSON em todo `body` (`app/frontend/src/services/api.ts:312-317`) e não havia renovação periódica nem retorno automático à entrada em `401`.
**Passos:**
1. Atualizar `domain.ts`, `telemetry.ts`, `streamingGuide.ts` e `TelemetriaCard.tsx` para suportar `TipoUsuario = 'local'` e propagar HTTP `401` do SSE.
2. Implementar `cadastrarUsuario`, `entrarComSenha` (`application/x-www-form-urlencoded`) e `renovarSessao` em `services/api.ts` mantendo `credentials: 'include'` e descartando `access_token` em memória após ler `expires_in`.
3. Implementar renovação proativa baseada em `expires_in` em `hooks/useAuth.ts` e tratamento centralizado de `401` em `hooks/useViagem.ts`, `RoteiroResult.tsx` e `App.tsx`.
4. Criar `components/LocalAuthForm.tsx` (abas acessíveis, foco gerenciado, tratamento de `401`, `409` e `422`), integrar em `Header.tsx`, atualizar `SessionHeader.tsx` e ajustar estilos da entrada em `styles/shell-auth.css`.
5. Cobrir cliente HTTP, formulário local, `SessionHeader`, renovação com temporizadores simulados, `401` e fluxo na SPA com testes unitários e de integração.
6. Validar com `vp check`, `vp test --coverage` e `vp build` no workspace `@guia/frontend`.
**Arquivos:**
- Criar: `app/frontend/src/components/LocalAuthForm.tsx`, `app/frontend/src/components/LocalAuthForm.test.tsx`, `app/frontend/src/components/SessionHeader.test.tsx`, `plans/32-cadastro-login-spa.md`
- Alterar: `app/frontend/src/types/domain.ts`, `app/frontend/src/services/api.ts`, `app/frontend/src/services/telemetry.ts`, `app/frontend/src/services/streamingGuide.ts`, `app/frontend/src/hooks/useAuth.ts`, `app/frontend/src/hooks/useViagem.ts`, `app/frontend/src/components/Header.tsx`, `app/frontend/src/components/SessionHeader.tsx`, `app/frontend/src/components/TelemetriaCard.tsx`, `app/frontend/src/components/RoteiroResult.tsx`, `app/frontend/src/components/index.ts`, `app/frontend/src/App.tsx`, `app/frontend/src/styles/shell-auth.css` e testes correspondentes.
**Contrato HTTP:** Sem mudança de contrato no servidor; consome os contratos da issue #27 (`POST /api/v1/usuarios/`, `POST /api/v1/auth/token`, `POST /api/v1/auth/refresh_token`) com cookie `HttpOnly` (`credentials: 'include'`).
**Banco:** Sem mudança.
**Dependências:** Nenhuma.
**Testes:** Sucesso de cadastro/login/renovação, erro `401` no login/renovação/rotas protegidas, `409` em e-mail duplicado, `422` por campo, navegação por teclado, exibição por tipo de conta e verificação de ausência de tokens em `localStorage`/`sessionStorage`.
**Riscos e dúvidas:**
- O contrato de `POST /api/v1/usuarios/`, `POST /api/v1/auth/token` e `POST /api/v1/auth/refresh_token` foi conferido contra o PR `#54` (`#27`), mesclado em `development`, incluindo o limite de `254` caracteres para e-mail (`AccountCreate.email` e `Form(max_length=254)`).
- A validação E2E de conta local em `/auth/session`, `/roteiros/*` e `/auth/logout` segue pendente da `#29` (ou integração equivalente do `CurrentAccount` nas rotas existentes). Nesta etapa os fluxos são verificados com respostas simuladas conforme previsto nas issues `#23` e `#32`.
