# 🇧🇷 Guia do Turista Inteligente

Aplicação web de planejamento de viagens pelo Brasil, organizada como monorepo com API **FastAPI/ASGI** e SPA **React 19 + TypeScript + Vite+**. A arquitetura separa interface, contratos HTTP, integrações e persistência, preservando as capacidades existentes do produto.

## 📚 Documentação de engenharia

A documentação do produto e da arquitetura está em [`docs/README.md`](docs/README.md).

O projeto é orquestrado pelo **Turborepo**. O backend fica em `app/backend`; o
frontend, em `app/frontend`. A migração reorganiza o sistema existente, sem adicionar
funcionalidades de produto.

---

## 🚀 Como Executar o Projeto Localmente

### 1. Clonar o Repositório e Acessar a Pasta

```bash
git clone https://github.com/orbita83/guia-turista-IV.git
cd guia-turista-IV
```

---

## 2. Instalar as dependências

Instale Node.js conforme `.node-version`, npm e [uv](https://docs.astral.sh/uv/).
As dependências Python ficam travadas em `app/backend/uv.lock`, com Python 3.14.
O `uv` baixa a versão certa e instala tudo com:

```powershell
cd app/backend
uv sync
```

---

### 3. Configurar as chaves e variáveis de ambiente

Copie `.env.example` para `.env` na raiz. Troque `SECRET_KEY` por um valor novo,
gerado com `python -c "import secrets; print(secrets.token_hex(32))"`. Troque também
`POSTGRES_PASSWORD` (apenas letras e números) e repita a senha em `DATABASE_URL`.
Preencha `GEMINI_API_KEY` para ativar a geração de guia; sem a chave, o backend mantém o texto de contingência existente.
`GOOGLE_CLIENT_ID` pode ser ajustado para o projeto OAuth correspondente. Não
publique `SECRET_KEY` nem a chave Gemini.

---

### 4. Iniciar a aplicação

#### Tudo em contêineres

```bash
docker compose up -d --build
```

Sobe o PostgreSQL, a API (porta 8001) com o esquema migrado e o site em
`http://localhost:8080`. Este caminho não exige o passo 2. Logs, parada e remoção de dados estão em
[`docs/operacao/execucao-e-runbook.md`](docs/operacao/execucao-e-runbook.md#subida-com-docker).

#### Desenvolvimento com recarga automática

```bash
docker compose up -d banco
cd app/backend
uv run alembic upgrade head
cd ../..
npm install
npm run dev
```

Acesse a SPA em `http://localhost:5173`. A API FastAPI roda em
`http://localhost:8001`; sua documentação OpenAPI fica em `/docs`.

---

## 📂 Estrutura do Projeto

```text
├── app/backend/           # FastAPI, serviços, schemas, dados e testes da API
├── app/frontend/          # SPA React, estilos, serviços e testes
├── plans/                 # Planos aprovados, um por issue
├── docs/                  # Documentação de produto e arquitetura
└── package.json           # Workspaces npm e tarefas Turborepo
```

---

## 🧪 Verificação

Os workspaces disponibilizam comandos de verificação pelo Turborepo:

```powershell
npm run check
npm test
npm run build
```

No backend, um único comando executa lint, tipos, testes e cobertura:

```powershell
cd app/backend
uv run task test
```

Para executar um workspace isoladamente:

```powershell
npm test --workspace @guia/backend
npm test --workspace @guia/frontend
```

Os testes usam dependências simuladas e não precisam de credenciais reais. Para
gerar guias com Gemini em execução local, configure `GEMINI_API_KEY` no `.env`.

As [evidências de QA](docs/qualidade/evidencias-qa.md) registram os cenários e gates
executados. O [roteiro do aluno 4](docs/operacao/apresentacao-aluno-4.md) inclui uma
demonstração isolada com provedores controlados, exemplos SSE/409/cancelamento,
download GPX e métricas Prometheus.
