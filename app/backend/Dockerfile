FROM python:3.14-slim

COPY --from=ghcr.io/astral-sh/uv:0.11.32 /uv /usr/local/bin/uv

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    PYTHONUNBUFFERED=1 \
    PATH="/app/.venv/bin:$PATH"

RUN useradd --system --create-home --uid 10001 guia \
    && mkdir -p /dados \
    && chown guia:guia /dados

WORKDIR /app

COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project

COPY . .
RUN uv sync --locked --no-dev
COPY --chmod=755 entrypoint.sh /app/entrypoint.sh

USER guia

EXPOSE 8001

ENTRYPOINT ["/app/entrypoint.sh"]
