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
.PHONY: up up-sandbox down restart logs ps llm-batch
up: ## Build and start the full stack in the background (runs migrations first)
	docker compose up -d --build

up-sandbox: ## Full stack whose worker runs experiments in local Docker sandboxes (dev only; replay, no spend)
	docker compose -f docker-compose.yml -f docker-compose.sandbox.yml up -d --build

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
.PHONY: migrate migration migrations-check invite admin
migrate: ## Apply all migrations to the database in DATABASE_URL (your .env)
	$(UV) run alembic upgrade head

migration: ## Autogenerate a migration from model changes: make migration m="add x to y" [rev=0003_name]
	@test -n "$(m)" || (echo 'usage: make migration m="describe the change"' && exit 1)
	$(UV) run alembic revision --autogenerate $(if $(rev),--rev-id $(rev)) -m "$(m)"

migrations-check: ## Fail if the models and the migrations disagree
	$(UV) run alembic upgrade head
	$(UV) run alembic check

admin: ## Give an existing account the admin role (Ops page): make admin email=you@example.org [revoke=1]
	$(UV) run python -m scripts.make_admin $(email) $(if $(revoke),--revoke)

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

# Stage 7 caps (your decisions; raised 16 Nov): Anthropic $3.50 this stage and $8.50 over all stages; Modal $10.
# Raised by Hassan on 16 Nov after the top-up: Stage 7 $3.50, all stages under $8.50.
LLM_CAPS := LLM_STAGE=stage-7 LLM_STAGE_CAP_USD=3.50 LLM_SPEND_CAP_USD=8.50
MODAL_CAPS := COMPUTE_STAGE=stage-7 COMPUTE_STAGE_CAP_USD=10.00

llm-record: ## SPENDS MONEY. Record one extraction (Stage 7 cap $3.50, all stages $8.50): make llm-record case=cc1_mlp
	$(LLM_CAPS) LLM_MODE=live $(UV) run python -m scripts.llm_record $(case)

llm-batch: ## SPENDS MONEY at batch prices (half). Record extractions as one Message Batch: make llm-batch cases=a,b [retries=1]
	$(LLM_CAPS) LLM_MODE=live $(UV) run python -m scripts.llm_batch $(cases) $(if $(retries),--retries $(retries))

coder-record: ## SPENDS MONEY. Record one Coder conversation (Stage 7 cap $3.50): make coder-record case=cc1_mlp
	$(LLM_CAPS) LLM_MODE=live $(UV) run python -m scripts.coder_record $(case)

overview-record: ## SPENDS MONEY (UI overhaul cap $2.00). Record a paper overview + answers: make overview-record case=cc1_mlp
	LLM_STAGE=ui-overhaul LLM_STAGE_CAP_USD=2.00 LLM_SPEND_CAP_USD=8.50 LLM_MODE=live $(UV) run python -m scripts.overview_record $(case)

spend-snapshot: ## Stage end: commit a dated copy of the live Modal spend log (backend/var; the Postgres ledger is the figure of record)
	@src=backend/var/modal_spend.jsonl; dst=backend/tests/recordings/modal_spend_snapshot_$$(date -u +%F).jsonl; \
	test -s "$$src" || { echo "no live spend log at $$src"; exit 1; }; \
	test ! -e "$$dst" || { echo "$$dst exists; snapshots are never overwritten"; exit 1; }; \
	cp "$$src" "$$dst" && sha256sum "$$src" "$$dst" && echo "now: git add $$dst"

.PHONY: spend-snapshot
modal-dod: ## SPENDS MODAL CREDIT (Stage 7 cap $10.00). DoD run: make modal-dod case=cc1_mlp|cc2_sir|cc3_adam|cc4_resnet|gpu_smoke|parser [args=--repeat]
	rm -rf infra/images/base-cpu/dist && uv --directory harness build -q --wheel -o ../infra/images/base-cpu/dist
	$(MODAL_CAPS) COMPUTE_BACKEND=modal LLM_MODE=replay $(UV) run python -m scripts.modal_dod $(case) $(args)

dod-record: ## SPENDS MONEY (Coder only). Record a DoD Study's Coder on local Docker, stop at approval: make dod-record case=cc4_resnet args=--clean
	$(LLM_CAPS) COMPUTE_BACKEND=docker LLM_MODE=live $(UV) run python -m scripts.modal_dod $(case) --until approval $(args)

compare-dod: ## Stage 4 DoD on local Docker (free): make compare-dod case=cc1_mlp|cc5_fabricated|cc2_sir|cc3_adam
	rm -rf infra/images/base-cpu/dist && uv --directory harness build -q --wheel -o ../infra/images/base-cpu/dist
	COMPUTE_BACKEND=docker LLM_MODE=replay $(UV) run python -m scripts.modal_dod $(case) $(args)

infer-dod: ## SPENDS MODAL CREDIT (Stage 5 cap $5.00). Inference DoD: make infer-dod case=cc1_mlp [backend=modal|docker] [args="--study <id>"]
	rm -rf infra/images/base-cpu/dist && uv --directory harness build -q --wheel -o ../infra/images/base-cpu/dist
	COMPUTE_BACKEND=$(or $(backend),modal) COMPUTE_STAGE=stage-5 COMPUTE_STAGE_CAP_USD=5.00 LLM_MODE=replay $(UV) run python -m scripts.infer_dod $(case) $(args)

e5-infer: ## E5 (v1.10 item 7): inference on a SynthPaper Study, local Docker only ($0); never overwrites a result: make e5-infer case=s7_mlp_01 study=<id> [out=<new folder>]
	rm -rf infra/images/base-cpu/dist && uv --directory harness build -q --wheel -o ../infra/images/base-cpu/dist
	COMPUTE_BACKEND=docker COMPUTE_STAGE=stage-7 COMPUTE_STAGE_CAP_USD=1.00 LLM_MODE=replay $(UV) run python -m scripts.infer_dod $(case) --study $(study) $(if $(out),--results-dir $(out))

preempt-dod: ## Stage 6 DoD: forced preemption resumes identically. backend=docker (free) | modal (SPENDS, a few cents) [gpu=T4]
	rm -rf infra/images/base-cpu/dist && uv --directory harness build -q --wheel -o ../infra/images/base-cpu/dist
	COMPUTE_BACKEND=$(or $(backend),docker) COMPUTE_STAGE=stage-6 COMPUTE_STAGE_CAP_USD=10.00 LLM_MODE=replay $(UV) run python -m scripts.preempt_dod --backend $(or $(backend),docker) --gpu $(or $(gpu),T4) --out ../eval/results/stage6/preempt_$(or $(backend),docker).json

package-dod: ## Stage 6 DoD: a Study's Reproduction Package re-runs in a clean container (free). make package-dod study=<id> [only=<run id>]
	rm -rf .package-dod && mkdir -p .package-dod eval/results/stage6
	$(UV) run python -m scripts.package_dod $(study) $(CURDIR)/.package-dod/package.tar.gz
	cd .package-dod && tar -xzf package.tar.gz && rm package.tar.gz && cd researchdex-* && \
		env -i PATH=/usr/local/bin:/usr/bin:/bin HOME=$(CURDIR)/.package-dod ONLY=$(only) \
		sh run.sh > ../run.log 2>&1; status=$$?; \
		tail -n 25 $(CURDIR)/.package-dod/run.log | tee $(CURDIR)/eval/results/stage6/package_dod.txt; \
		exit $$status

synthpapers: ## Run the SynthPaper experiments and write eval/synthpapers/out (changes recordings' keys)
	$(UV) run --group eval python ../eval/synthpapers/generate.py

contracts: ## Regenerate contracts/schema/*.json from the Pydantic contracts
	$(UV) run python -m scripts.export_contracts

.PHONY: docs-links
docs-links: ## Fail if a relative link in a Markdown file points to a missing file or heading
	python3 scripts/check_links.py

contracts-check: ## Fail if committed contract schemas are stale
	$(UV) run python -m scripts.export_contracts --check

infer-check: ## rdx-infer (Stage 5 NPE engine): lint, format, types and the toy analytic-posterior tests
	uv --directory infer run ruff check .
	uv --directory infer run ruff format --check .
	uv --directory infer run mypy
	OMP_NUM_THREADS=2 uv --directory infer run pytest -q

harness-check: ## rdx-harness: lint, format, types and tests (installed in experiment images)
	uv --directory harness run ruff check .
	uv --directory harness run ruff format --check .
	uv --directory harness run mypy
	uv --directory harness run pytest -q

check: lint typecheck contracts-check test harness-check infer-check ## Everything CI runs on the backend

# ---------------------------------------------------------------- housekeeping
.PHONY: harness-check infer-check images images-lock test-sandbox

BASE_CPU := infra/images/base-cpu
images-lock: ## Re-resolve the base image lock (wheels only, hashed). Commit the result.
	uv pip compile $(BASE_CPU)/requirements.in --only-binary :all: --python-version 3.12 \
		--python-platform x86_64-manylinux_2_28 --index-url https://pypi.org/simple \
		--extra-index-url https://download.pytorch.org/whl/cpu --index-strategy first-index \
		--generate-hashes --emit-index-url -o $(BASE_CPU)/requirements.lock
	uv pip compile infra/images/base-gpu/requirements.in --only-binary :all: --python-version 3.12 \
		--python-platform x86_64-manylinux_2_28 --index-url https://pypi.org/simple \
		--generate-hashes --emit-index-url -o infra/images/base-gpu/requirements.lock

images: ## Build the sandbox images (rdx-base-cpu, rdx-parser) from the committed locks
	rm -rf $(BASE_CPU)/dist && uv --directory harness build -q --wheel -o ../$(BASE_CPU)/dist
	docker build -q -t rdx-base-cpu:dev $(BASE_CPU)
	cp $(BACKEND)/app/ingest/parse.py infra/images/parser/parse.py
	docker build -q -t rdx-parser:dev infra/images/parser

test-sandbox: ## Sandbox security suite against real containers (needs Docker and `make images`)
	RDX_SANDBOX=1 $(UV) run pytest -m sandbox -p no:cacheprovider -q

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

e2e-stack: ## Product journey on the local compose stack (needs `OIDC_FAKE_ENABLED=true make up-sandbox`)
	cd frontend && pnpm exec playwright test -c playwright.stack.config.ts

e2e: ## Browser tests on Chromium and WebKit at phone and tablet sizes (needs `make up-deps`)
	@url="$$($(UV) run python -m tests.e2e_setup)" && cd frontend && RDX_E2E_DATABASE_URL="$$url" pnpm exec playwright test

# ---------------------------------------------------------------- deployment (Stage 7, ADR 0015)
.PHONY: harness-wheel images-prod deploy backup-local restore-drill prodlike-up prodlike-check prodlike-stop
PRODLIKE := RDX_TAG=local RDX_REGISTRY=rdx RDX_ENV_FILE=$(CURDIR)/infra/prodlike/settings \
	RDX_HOST=localhost RDX_TLS=internal RDX_HTTP_PORT=8080 RDX_HTTPS_PORT=8443 \
	POSTGRES_PASSWORD=prodlike S3_ACCESS_KEY=prodlike S3_SECRET_KEY=prodlike-secret \
	docker compose -p rdx-prodlike -f infra/compose.prod.yml -f infra/prodlike/compose.yml

harness-wheel: ## Build the harness wheel into infra/images/base-cpu/dist (Modal images install it)
	rm -f $(BASE_CPU)/dist/*.whl
	uv --directory harness build -q --wheel -o ../$(BASE_CPU)/dist

images-prod: harness-wheel ## Build the production images locally as rdx/researchdex-{api,web}:local (CI pushes to GHCR)
	docker build -q -t rdx/researchdex-api:local --target runtime \
		--build-context infer=infer/src/rdx_infer --build-context images=infra/images backend
	docker build -q -t rdx/researchdex-web:local --build-context caddy=infra/caddy frontend

deploy: ## Deploy an image tag to the VM (image digests checked): make deploy tag=<sha> DEPLOY_HOST=<host> DEPLOY_USER=<user> [unverified=1]
	@test -n "$(tag)" && test -n "$(DEPLOY_HOST)" && test -n "$(DEPLOY_USER)" || \
		{ echo "usage: make deploy tag=<git sha> DEPLOY_HOST=<host> DEPLOY_USER=<user> [unverified=1]"; exit 2; }
	@mkdir -p .deploy && : > .deploy/digests.env
	@# Security audit L5: the digests that the Release images run pushed for this commit; the VM
	@# refuses any other image. A tag built before L5 has none: deploy it only with unverified=1.
	@if [ -z "$(unverified)" ]; then \
		run=$$(gh run list --workflow images.yml --commit "$(tag)" --status success --limit 1 \
			--json databaseId --jq '.[0].databaseId'); \
		[ -n "$$run" ] || { echo "no successful Release images run for $(tag) (or unverified=1)"; exit 1; }; \
		dl=$$(mktemp -d .deploy/dl.XXXXXX); \
		gh run download "$$run" -n image-digests -D "$$dl" || \
			{ echo "run $$run has no image-digests (built before L5? then unverified=1)"; exit 1; }; \
		grep -E '^RDX_(API|WEB)_DIGEST=sha256:[0-9a-f]{64}$$' "$$dl/digests.env" > .deploy/digests.env; \
		[ "$$(wc -l < .deploy/digests.env)" = 2 ] || { echo "malformed digests in run $$run"; exit 1; }; \
		echo "expected digests (Release images run $$run):"; cat .deploy/digests.env; \
	else echo "WARNING: unverified=1: the VM will not check the image digests"; fi
	@# The compose file and scripts come from the deployed commit, so a rollback uses its own.
	@for f in infra/compose.prod.yml infra/deploy/deploy.sh \
		infra/backup/backup.sh infra/backup/restore_drill.sh infra/backup/table_fingerprints.sql; do \
		git show "$(tag):$$f" > ".deploy/$$(basename $$f)" || exit 1; done && \
		chmod +x .deploy/*.sh && cd .deploy && scp -q compose.prod.yml deploy.sh backup.sh \
		restore_drill.sh table_fingerprints.sql "$(DEPLOY_USER)@$(DEPLOY_HOST):/opt/researchdex/"
	ssh "$(DEPLOY_USER)@$(DEPLOY_HOST)" "RDX_TAG=$(tag) $$(tr '\n' ' ' < .deploy/digests.env)\
		$(if $(unverified),RDX_ALLOW_UNVERIFIED=1) /opt/researchdex/deploy.sh"

backup-local: ## Back up the local dev stack into backups/<stamp> (the production script)
	RDX_COMPOSE="docker compose -f docker-compose.yml" BACKUP_DIR=$(CURDIR)/backups infra/backup/backup.sh

restore-drill: ## Restore drill: make restore-drill [dir=backups/<stamp>] (no dir: back up the dev stack first)
	@if [ -z "$(dir)" ]; then $(MAKE) --no-print-directory backup-local; fi
	RDX_COMPOSE="$${RDX_COMPOSE:-docker compose -f docker-compose.yml}" infra/backup/restore_drill.sh \
		"$${dir:-$$(ls -d $(CURDIR)/backups/2*/ | sort | tail -1)}"

prodlike-up: images-prod ## Run the production compose locally at https://localhost:8443 (no Modal, no live calls)
	$(PRODLIKE) up -d

prodlike-check: ## Smoke-test the local prod-like stack through Caddy
	infra/prodlike/check.sh https://localhost:8443

prodlike-stop: ## Stop the local prod-like stack (its volumes are kept)
	$(PRODLIKE) stop

# ---------------------------------------------------------------- evaluation dashboard (Stage 7 Slice 6)
.PHONY: eval-dashboard
eval-dashboard: ## Copy the committed Stage 7 results into the dashboard's data file (no recomputation)
	python3 eval/stage7_dashboard_data.py

# ---------------------------------------------------------------- offline demo (Stage 7 Slice 4)
.PHONY: demo-export demo-build demo-preview e2e-demo
# CC4 (0c158470) is left out: its frozen report predates the operator relabel (Slice 0) and says
# "added by the owner". The clean CC4 re-run replaces it.
DEMO_STUDIES ?= 4bfc41bf-6a54-4b5a-a586-b4eb068fe700,aa2fc8f3-f078-4345-87eb-283904a993a1,9b6683cc-1044-46b2-b35d-a5f93c9a7004,6d590abd-f58c-4ed7-a8f8-3c5ec21ba76a,cfb8cc81-2467-4e8c-ba55-1e518948e2cb

demo-export: ## Export recorded Studies to frontend/public/demo: make demo-export [studies=id,id] [nopdf=1]
	$(UV) run python -m scripts.demo_export $(or $(studies),$(DEMO_STUDIES)) $(if $(nopdf),--no-pdf)

demo-build: ## Build the offline demo (no backend, no network) into frontend/dist-demo
	cd frontend && VITE_DEMO=1 pnpm exec vite build --outDir dist-demo

demo-preview: demo-build ## Serve the offline demo on http://<this machine>:4173 (phones on the same Wi-Fi)
	cd frontend && pnpm exec vite preview --outDir dist-demo --host --port 4173 --strictPort

e2e-demo: demo-build ## Browser journey on the offline demo build (Chromium + WebKit, phone)
	cd frontend && pnpm exec playwright test -c playwright.demo.config.ts
