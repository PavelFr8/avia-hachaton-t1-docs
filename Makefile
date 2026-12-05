# Команды проекта (docs/development.md, раздел 4).
.PHONY: install check lint test gen-api check-api run run-backend run-frontend mocks eval

install:
	cd backend && uv sync
	cd frontend && npm ci

lint:
	cd backend && uv run black --check . && uv run flake8
	cd frontend && npm run lint && npm run typecheck

test:
	cd backend && uv run pytest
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

run-frontend:
	cd frontend && npm run dev

run:
	$(MAKE) -j2 run-backend run-frontend

mocks:
	cd frontend && npm run dev:mocks

eval:
	cd backend && uv run python ../eval/metrics.py
