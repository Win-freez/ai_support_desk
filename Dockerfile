FROM ghcr.io/astral-sh/uv:0.11.2 AS uv
FROM python:3.12-slim-bookworm AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    PATH="/app/.venv/bin:$PATH" UV_PYTHON_DOWNLOADS=never UV_LINK_MODE=copy
WORKDIR /app
RUN useradd --create-home --uid 10001 desk
COPY pyproject.toml uv.lock ./
RUN --mount=from=uv,source=/uv,target=/bin/uv \
    --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-install-project

FROM base AS test
RUN --mount=from=uv,source=/uv,target=/bin/uv \
    --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-install-project
COPY alembic.ini ./
COPY migrations migrations
COPY src src
COPY tests tests
USER desk
CMD ["pytest", "-q", "-W", "error", "-p", "no:cacheprovider"]

FROM base AS runtime
COPY alembic.ini ./
COPY migrations migrations
COPY src src
USER desk
EXPOSE 8000
CMD ["uvicorn", "src.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000"]
