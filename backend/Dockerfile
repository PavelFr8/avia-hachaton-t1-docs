# Сборка из корня репозитория: docker compose build
FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.13 /uv /usr/local/bin/uv
ENV UV_PYTHON_DOWNLOADS=never UV_COMPILE_BYTECODE=1 DATA_DIR=/data
RUN apt-get update && apt-get install -y --no-install-recommends \
    tesseract-ocr tesseract-ocr-rus tesseract-ocr-eng \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /app/backend
COPY backend/pyproject.toml backend/uv.lock backend/.python-version ./
RUN uv sync --frozen --no-dev --no-install-project
COPY backend/ ./
COPY contracts/ /app/contracts/
COPY eval/checkpoint/*-quality.json /app/eval/checkpoint/
COPY eval/directive-quality/gold.json /app/eval/directive-quality/gold.json
COPY eval/expert-pack/gold.json /app/eval/expert-pack/gold.json
COPY corpus/synthetic/demo/ /app/corpus/synthetic/demo/
COPY corpus/synthetic/set_A/ /app/corpus/synthetic/set_A/
COPY corpus/synthetic/set_B/ /app/corpus/synthetic/set_B/
RUN uv sync --frozen --no-dev
EXPOSE 8000
CMD ["uv", "run", "--no-dev", "uvicorn", "sbornik.api.main:app", "--host", "0.0.0.0", "--port", "8000"]
