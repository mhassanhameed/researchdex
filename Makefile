# ResearchDex developer commands. Run `make help` for the list.
# Every CI check has a local target with the same name, so "green locally" == "green in CI".

SHELL := /bin/bash
.DEFAULT_GOAL := help
BACKEND := backend
UV := uv --directory $(BACKEND)

.PHONY: help
help: ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-14s\033[0m %s\n", $$1, $$2}'

# ---------------------------------------------------------------- setup
.PHONY: setup
setup: ## First-time setup: .env, backend deps, git hooks
	@test -f .env || (cp .env.example .env && echo "created .env from .env.example")
	$(UV) sync --frozen
	$(UV) run pre-commit install --install-hooks

# ---------------------------------------------------------------- stack
.PHONY: up down restart logs ps
up: ## Build and start the full stack in the background (runs migrations first)
	docker compose up -d --build

down: ## Stop the stack (volumes kept)
	docker compose down

restart: down up ## Restart the stack

logs: ## Tail logs of all services
	docker compose logs -f --tail=100

ps: ## Show service status
	docker compose ps

.PHONY: dev
dev: ## Run the API on the host with auto-reload (needs `make up-deps`)
	$(UV) run uvicorn app.main:create_app --factory --reload --port 8000

.PHONY: up-deps
up-deps: ## Start Postgres, Redis and SeaweedFS, and create the bucket (for `make dev` and tests)
	docker compose up -d --wait postgres redis seaweedfs
	$(UV) run python -m scripts.ensure_bucket

# ---------------------------------------------------------------- database
.PHONY: migrate migration migrations-check invite
migrate: ## Apply all migrations to the database in DATABASE_URL (your .env)
	$(UV) run alembic upgrade head

migration: ## Autogenerate a migration from model changes: make migration m="add x to y" [rev=0003_name]
	@test -n "$(m)" || (echo 'usage: make migration m="describe the change"' && exit 1)
	$(UV) run alembic revision --autogenerate $(if $(rev),--rev-id $(rev)) -m "$(m)"

migrations-check: ## Fail if the models and the migrations disagree
	$(UV) run alembic upgrade head
	$(UV) run alembic check

invite: ## Print a new single-use invite code: make invite [days=7]
	$(UV) run python -m scripts.invite $(if $(days),--days $(days))

# ---------------------------------------------------------------- quality
.PHONY: lint format typecheck test test-unit contracts contracts-check check
lint: ## Ruff lint + format check
	$(UV) run ruff check .
	$(UV) run ruff format --check .

format: ## Auto-fix lint issues and format code
	$(UV) run ruff check --fix .
	$(UV) run ruff format .

typecheck: ## mypy (strict)
	$(UV) run mypy

test: ## All backend tests with coverage; fails if services are down (run `make up-deps`)
	RDX_REQUIRE_INTEGRATION=$${RDX_REQUIRE_INTEGRATION:-1} $(UV) run pytest --cov --cov-report=term-missing

test-unit: ## Only the fast tests that need no Postgres/Redis
	$(UV) run pytest -m "not integration"

llm-record: ## SPENDS MONEY. Record one extraction, capped by LLM_SPEND_CAP_USD: make llm-record case=cc1_mlp
	LLM_MODE=live $(UV) run python -m scripts.llm_record $(case)

synthpapers: ## Run the SynthPaper experiments and write eval/synthpapers/out (changes recordings' keys)
	$(UV) run --group eval python ../eval/synthpapers/generate.py

contracts: ## Regenerate contracts/schema/*.json from the Pydantic contracts
	$(UV) run python -m scripts.export_contracts

contracts-check: ## Fail if committed contract schemas are stale
	$(UV) run python -m scripts.export_contracts --check

check: lint typecheck contracts-check test ## Everything CI runs on the backend

# ---------------------------------------------------------------- housekeeping
.PHONY: clean nuke
clean: ## Remove caches and coverage files
	find . -type d \( -name __pycache__ -o -name .pytest_cache -o -name .mypy_cache -o -name .ruff_cache \) -prune -exec rm -rf {} +
	rm -f $(BACKEND)/.coverage

nuke: ## Stop the stack AND delete its data volumes (asks first)
	@read -p "Delete all local Postgres/Redis/SeaweedFS data? [y/N] " ans && [ "$$ans" = y ] && docker compose down -v || echo "aborted"

# ---------------------------------------------------------------- frontend
.PHONY: web-install web-dev web-types web-types-check web-check e2e
web-install: ## Install frontend dependencies from the lockfile
	cd frontend && pnpm install --frozen-lockfile

web-dev: ## Run the frontend dev server (proxies /api to the backend)
	cd frontend && pnpm dev

web-types: ## Regenerate TypeScript API types from the backend OpenAPI schema
	$(UV) run python -m scripts.export_openapi ../frontend/openapi.json
	cd frontend && pnpm exec openapi-typescript openapi.json -o src/api/schema.d.ts

web-types-check: web-types ## Fail if the committed API types are stale
	git diff --exit-code -- frontend/src/api/schema.d.ts

web-check: ## Frontend types, lint, formatting and unit tests
	cd frontend && pnpm typecheck && pnpm lint && pnpm format:check && pnpm test

e2e: ## Browser tests on Chromium and WebKit at a phone viewport (needs `make up-deps`)
	@url="$$($(UV) run python -m tests.e2e_setup)" && cd frontend && RDX_E2E_DATABASE_URL="$$url" pnpm exec playwright test
