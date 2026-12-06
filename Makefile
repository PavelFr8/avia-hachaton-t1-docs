# Команды проекта (docs/development.md, раздел 4).
.PHONY: install check lint test gen-api check-api run run-backend run-exporter run-frontend mocks eval

install:
	cd backend && uv sync
	cd exporter && uv sync
	cd frontend && npm ci

lint:
	cd backend && uv run black --check . && uv run flake8
	cd exporter && uv run black --check . && uv run flake8
	cd frontend && npm run lint && npm run typecheck

test:
	cd backend && uv run pytest
	uv run --project backend python -m pytest eval
	cd exporter && uv run pytest
	cd frontend && npm test

# OpenAPI бэка → frontend/openapi.json → frontend/src/api/schema.d.ts
gen-api:
	cd backend && uv run python -m sbornik.api.openapi_dump > ../frontend/openapi.json
	cd frontend && npm run gen:api

# типы фронта совпадают с бэком (обязательный тест 9)
check-api: gen-api
	git diff --exit-code -- frontend/openapi.json frontend/src/api/schema.d.ts

check: lint test check-api

run-backend:
	cd backend && uv run uvicorn sbornik.api.main:app --reload --port 8000

run-exporter:
	cd exporter && uv run uvicorn sbornik_exporter.main:app --reload --port 8001

run-frontend:
	cd frontend && npm run dev

run:
	$(MAKE) -j3 run-backend run-exporter run-frontend

mocks:
	cd frontend && npm run dev:mocks

eval:
	cd backend && uv run python ../eval/metrics.py
