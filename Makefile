# Root Makefile — the one entry point for running, checking and shipping the repo.
#
# Contract (`devops` owns this file):
#   - Every target executes inside a container. No host toolchain, ever.
#   - Keep the target names below: the agents, the skills, and CI depend on them.
#   - `make check` is exactly the gate CI runs (.github/workflows/ci.yml, one job
#     per piece: lint+test per component, plus check-terms-version), and the
#     deploy workflows don't build an image until it passes.
#   - Each component stays independently runnable (`up-frontend`, `up-backend`).
#   - Each component owns its compose files; this file drives them, and they meet
#     on the external `linker` network.
#
# Still stubs, failing loudly rather than pretending to work: `migrate` (there is
# no migration tool yet) and `clean` (it would delete local data, so wiring it is
# a human's call).

TODO = @echo "Makefile: target '$@' is not filled in yet — see the header." && exit 1

## --- check images (rebuilt per run; the Docker layer cache keeps it fast) ----
BACKEND_TEST_IMAGE   := file-linker-backend:test
FRONTEND_CHECK_IMAGE := file-linker-frontend:check
BACKEND_TEST_BUILD   := docker build -f backend/build/Dockerfile --target test -t $(BACKEND_TEST_IMAGE) backend
FRONTEND_CHECK_BUILD := docker build -f frontend/build/Dockerfile -t $(FRONTEND_CHECK_IMAGE) frontend
# Cross-component checks: a bare shell over the repo, mounted read-only.
RUN_REPO_SH          := docker run --rm -v "$(CURDIR):/repo:ro" -w /repo alpine:3 sh

## --- infrastructure + backend ---------------------------------------------
# Project names match infrastructure/Makefile and backend/Makefile, so both
# entry points manage the same containers.
NETWORK              := linker
COMPOSE_STORAGE      := docker compose -p storage -f infrastructure/storage/docker-compose.yml
COMPOSE_MONGO        := docker compose -p mongodb --env-file infrastructure/mongodb/.env -f infrastructure/mongodb/docker-compose.yml
COMPOSE_REDIS        := docker compose -p redis -f infrastructure/redis/docker-compose.yml
COMPOSE_BACKEND      := docker compose -p linker -f backend/build/docker-compose.yml
BACKEND_URL          := http://localhost:10000

## --- frontend ------------------------------------------------------------
FRONTEND_PROJECT     := linker-frontend
COMPOSE_FRONTEND     := docker compose -p $(FRONTEND_PROJECT) -f frontend/build/docker-compose.yml
COMPOSE_FRONTEND_TST := docker compose -p $(FRONTEND_PROJECT)-test -f frontend/build/docker-compose.test.yml
# One-shot runner: --rm so nothing is left behind, --build so a changed
# package-lock.json is picked up without a separate `make build`.
RUN_FRONTEND         := $(COMPOSE_FRONTEND_TST) run --rm --build frontend-test
FRONTEND_TEST        := npm run test
FRONTEND_LINT        := npm run lint
FRONTEND_URL         := http://localhost:13000

# Every compose project in the stack, in start order.
PROJECTS             := storage mongodb redis linker $(FRONTEND_PROJECT)

.DEFAULT_GOAL := help
.PHONY: help up up-infra up-frontend up-backend setup-storage down restart ps logs \
        build rebuild sh-frontend sh-backend test test-frontend test-backend e2e \
        lint lint-frontend lint-backend fmt check check-terms-version migrate clean network \
        env-infra env-backend env-frontend

help: ## Show available targets
	@grep -hE '^[a-zA-Z0-9_-]+:.*## ' $(MAKEFILE_LIST) \
	  | awk 'BEGIN{FS=":.*?## "}{printf "  \033[36m%-20s\033[0m %s\n", $$1, $$2}'

## --- run ---------------------------------------------------------------

up: up-backend up-frontend ## Start the full stack (detached)

up-infra: network env-infra ## Start file storage, MongoDB and Redis
	$(COMPOSE_STORAGE) up -d
	$(COMPOSE_MONGO) up -d
	$(COMPOSE_REDIS) up -d

setup-storage: env-infra ## Create the storage bucket (once, after the first up-infra)
	$(COMPOSE_STORAGE) exec storage sh /storage/setup.sh

up-frontend: network env-frontend ## Start only the frontend and what it depends on
	$(COMPOSE_FRONTEND) up -d --build
	@echo "frontend: $(FRONTEND_URL)"

up-backend: up-infra env-backend ## Start only the backend and what it depends on
	$(COMPOSE_BACKEND) up -d --build
	@echo "backend: $(BACKEND_URL)"

down: ## Stop the stack, keep volumes
	@for p in $(PROJECTS); do docker compose -p $$p down; done

restart: down up ## Restart the full stack

ps: ## Show container status
	@for p in $(PROJECTS); do docker compose -p $$p ps; done

logs: ## Tail logs from all services (make logs S=<container> for one)
	@if [ -n "$(S)" ]; then docker logs -f --tail 100 "$(S)"; else \
	  pids=; trap 'kill $$pids 2>/dev/null' INT TERM; \
	  for p in $(PROJECTS); do docker compose -p $$p logs -f --tail 50 & pids="$$pids $$!"; done; \
	  wait; \
	fi

## --- build -------------------------------------------------------------

build: env-backend env-frontend ## Build all images
	$(COMPOSE_BACKEND) build
	$(COMPOSE_FRONTEND) build

rebuild: env-backend env-frontend ## Rebuild all images from scratch
	$(COMPOSE_BACKEND) build --no-cache
	$(COMPOSE_FRONTEND) build --no-cache

sh-frontend: ## Shell into the frontend container
	@if [ -n "$$($(COMPOSE_FRONTEND) ps -q file-linker-frontend 2>/dev/null)" ]; then \
	  $(COMPOSE_FRONTEND) exec file-linker-frontend sh; \
	else \
	  echo "frontend is not running — opening a one-shot container instead"; \
	  $(RUN_FRONTEND) sh; \
	fi

sh-backend: ## Shell into the backend container
	@if [ -n "$$($(COMPOSE_BACKEND) ps -q file-linker 2>/dev/null)" ]; then \
	  $(COMPOSE_BACKEND) exec file-linker sh; \
	else \
	  echo "backend is not running — opening a one-shot container instead"; \
	  $(BACKEND_TEST_BUILD) && docker run --rm -it $(BACKEND_TEST_IMAGE) sh; \
	fi

## --- verify ------------------------------------------------------------

test: test-frontend test-backend ## Run every test suite

test-frontend: ## Run frontend tests in its container
	$(RUN_FRONTEND) $(FRONTEND_TEST)

test-backend: ## Run backend tests (pytest) in its container
	$(BACKEND_TEST_BUILD)
	docker run --rm $(BACKEND_TEST_IMAGE) .venv/bin/pytest

e2e: up ## Bring the stack up for browser E2E (driven via the Playwright MCP)
	@echo "E2E target: $(FRONTEND_URL) — drive it with the Playwright MCP"

lint: lint-frontend lint-backend ## Lint every component

lint-frontend: ## Lint the frontend (ESLint) and check the production build, in containers
	$(RUN_FRONTEND) $(FRONTEND_LINT)
	$(FRONTEND_CHECK_BUILD)
	docker run --rm $(FRONTEND_CHECK_IMAGE) npm run build

lint-backend: ## Lint + typecheck the backend (ruff, mypy) in its container
	$(BACKEND_TEST_BUILD)
	docker run --rm $(BACKEND_TEST_IMAGE) sh -c ".venv/bin/ruff check . && .venv/bin/mypy ."

fmt: ## Format the backend in place with ruff (the frontend has no formatter)
	$(BACKEND_TEST_BUILD)
	docker run --rm \
	  -v "$(CURDIR)/backend/app/src:/app/src" \
	  -v "$(CURDIR)/backend/app/main.py:/app/main.py" \
	  -v "$(CURDIR)/backend/tests:/app/tests" \
	  $(BACKEND_TEST_IMAGE) sh -c ".venv/bin/ruff check --fix src tests main.py && .venv/bin/ruff format src tests main.py"

check-terms-version: ## Fail if backend and frontend TERMS_VERSION differ
	@$(RUN_REPO_SH) infrastructure/scripts/check-terms-version.sh

check: lint test check-terms-version ## Full pre-PR gate — must be green before a PR is opened

## --- data --------------------------------------------------------------

migrate: ## Apply database migrations
	$(TODO)

clean: ## Stop everything and delete volumes (destroys local data)
	$(TODO)

## --- internal ----------------------------------------------------------

# The components share one external docker network so each can be started on
# its own and still reach the others. Creating it is idempotent.
network:
	@docker network inspect $(NETWORK) >/dev/null 2>&1 || docker network create $(NETWORK)

# Compose reports a missing env_file cryptically; say what to do instead.
env-infra:
	@for d in infrastructure/storage infrastructure/mongodb; do $(call need_env,$$d); done

env-backend:
	@$(call need_env,backend/build)

env-frontend:
	@$(call need_env,frontend/build)

need_env = [ -f $(1)/.env ] || { echo "missing $(1)/.env — copy $(1)/.env.example to it and fill it in"; exit 1; }
