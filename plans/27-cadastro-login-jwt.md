# Plano: cadastro, login com senha e JWT (issue #27)

**Objetivo:** as 7 rotas da issue funcionam com Argon2 e JWT, por Bearer ou cookie. Google, visitante e viagens continuam iguais.

**Estado atual:**

- Só há login por sessão (`routers/auth.py`, `SessionMiddleware` em `main.py`).
- `users` já tem `email` único e `password_hash`; o banco não muda.
- `SECRET_KEY` tem valor padrão aleatório (`core/config.py`), o que contraria SE-02.
- O CORS não libera `PUT` nem `Authorization`.
- Não existe `app/repositories`. `pwdlib`, `pyjwt` e `freezegun` já estão no `pyproject.toml`.

**Passos:**

1. **Base.** `core/security.py` com hash e verificação Argon2, criação e leitura do JWT (`sub`, `auth_time`, `exp`). `Settings` ganha `ALGORITHM` e `ACCESS_TOKEN_EXPIRE_MINUTES`, e `SECRET_KEY` passa a ser obrigatória. A suíte define a chave no `conftest.py`.
2. **Conta.** `repositories/users.py`, `services/users.py` (`IntegrityError` → `rollback` → 409), `schemas/users.py` (senha de 8 a 128) e `routers/users.py`, com 403 antes de consultar o alvo.
3. **Token.** `services/auth.py` e `routers/tokens.py` (`/auth/token` e `/auth/refresh_token`, com corpo e cookie). Dependência `CurrentAccount`: Bearer antes do cookie, usuário confirmado no banco, todo 401 com `WWW-Authenticate: Bearer`. `PUT` e `Authorization` no CORS.
4. **Docs e verificação.** `docs/api/contratos.md`, `.env.example` e a bateria completa.

**Arquivos:**

- Criar: `core/security.py`, `repositories/users.py`, `services/users.py`, `services/auth.py`, `schemas/users.py`, `routers/users.py`, `routers/tokens.py`, `tests/test_security.py`, `tests/test_users.py`, `tests/test_auth_token.py` e este plano.
- Alterar: `core/config.py`, `dependencies.py`, `main.py`, `tests/conftest.py`, `tests/test_config_security.py`, `docs/api/contratos.md` e `.env.example`.

**Contrato HTTP:** só rotas novas, conforme a tabela da issue. As rotas atuais não mudam.

**Banco:** sem mudança e sem migração.

**Dependências:** nenhuma.

**Testes:**

- Sucesso, 422 e cada erro declarado por rota, além de conta alheia (403).
- Com `freezegun`: token aceito aos 29:59 e recusado aos 30:00; renovação recusada depois de 8 horas.
- Token adulterado, sem `sub`, de conta removida, por cookie e por Bearer, e prioridade do Bearer.
- O banco guarda só o hash; e-mail inexistente e senha errada recebem a mesma resposta.

**Riscos e dúvidas (decididos na aprovação):**

- Planejar e listar viagens continuam só por sessão até a migração de Google e visitante, fora do escopo da issue.
- Renovação só com token válido e antes de 8 horas desde `auth_time`; o token novo dura 30 minutos.
- O `PUT` troca `nome`, `email` e `senha` juntos.
- O `Secure` do cookie reaproveita `SESSION_COOKIE_SECURE`.
- O e-mail é gravado em minúsculas.
- O teste de `SECRET_KEY` aleatória em `test_config_security.py` passa a exigir erro sem a chave.

Aprovado pelo desenvolvedor em 16/12/2026.
