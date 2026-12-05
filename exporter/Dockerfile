# Сборка из корня репозитория: docker compose build
FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.13 /uv /usr/local/bin/uv
ENV UV_PYTHON_DOWNLOADS=never UV_COMPILE_BYTECODE=1 DATA_DIR=/data
WORKDIR /app/exporter
COPY exporter/pyproject.toml exporter/uv.lock exporter/.python-version ./
RUN uv sync --frozen --no-dev --no-install-project
COPY exporter/ ./
RUN uv sync --frozen --no-dev
EXPOSE 8001
CMD ["uv", "run", "--no-dev", "uvicorn", "sbornik_exporter.main:app", "--host", "0.0.0.0", "--port", "8001"]
