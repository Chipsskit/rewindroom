FROM python:3.13-slim
COPY --from=ghcr.io/astral-sh/uv:0.11 /uv /usr/local/bin/uv
ENV UV_LINK_MODE=copy UV_COMPILE_BYTECODE=1 PYTHONUNBUFFERED=1 PATH=/app/.venv/bin:$PATH
WORKDIR /app

# The packages change rarely and our code often. In this order, Docker can reuse the slow part.
COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --frozen --no-dev --no-install-project
COPY src src
COPY migrations migrations
RUN uv sync --frozen --no-dev

RUN useradd --system --no-create-home rewindroom
USER rewindroom
EXPOSE 8000
# One worker process: the live rooms are held in memory (docs/decisions.md, D19).
CMD ["sh", "-c", "exec uvicorn --factory rewindroom.app:create_app --host 0.0.0.0 --port ${PORT:-8000}"]
