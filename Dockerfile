FROM ghcr.io/astral-sh/uv:0.9.28 AS uv

FROM python:3.12-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app
RUN groupadd --gid 10001 app && useradd --uid 10001 --gid app --create-home app
COPY . .
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_PROJECT_ENVIRONMENT=/opt/venv PATH="/opt/venv/bin:$PATH"
RUN uv sync --project backend --locked --no-dev --no-editable
ENV PYTHONPATH=/app/backend
USER app
CMD ["python", "-m", "src.ingestion.cli", "--help"]
