FROM python:3.13-slim
LABEL org.opencontainers.image.source=https://github.com/kalich5/ev-route-optimizer

COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv
WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy PATH="/app/.venv/bin:$PATH"

COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev
COPY . .

RUN useradd --system --uid 10001 app
USER app

EXPOSE 8000
CMD ["uvicorn", "ev_api.main:app", "--host", "0.0.0.0", "--port", "8000"]
