# Root Makefile — the one entry point for the project.
#
# Contract — `devops` owns this file:
#   - Every target executes inside a container. No host toolchain, ever.
#   - Keep the target names below: the agents, the skills, and CI depend on them.
#   - `make check` must be exactly the gate CI runs.
#   - Each component stays independently runnable (`up-frontend`, `up-backend`).
#   - Add targets for new components the same way; don't work around this file.

## --- check images (rebuilt per run; the Docker layer cache keeps it fast) ----
BACKEND_TEST_IMAGE   := file-linker-backend:test
FRONTEND_TEST_IMAGE  := linker_frontend_test
# Extra `docker build` flags for the check images; CI passes its layer cache here.
BUILD_FLAGS ?=
BACKEND_TEST_BUILD   := docker build $(BUILD_FLAGS) -f backend/build/Dockerfile --target test -t $(BACKEND_TEST_IMAGE) backend
FRONTEND_TEST_BUILD  := docker build $(BUILD_FLAGS) -f frontend/build/Dockerfile --target test -t $(FRONTEND_TEST_IMAGE) frontend

## --- components -----------------------------------------------------------
# Each component owns its compose files; this Makefile drives them directly.
# Project names match backend/Makefile and infrastructure/Makefile, so both
# entry points manage the same containers and volumes.
COMPOSE_MINIO        := docker compose -p minio --env-file infrastructure/minio/.env -f infrastructure/minio/docker-compose.yml
COMPOSE_MONGO        := docker compose -p mongodb --env-file infrastructure/mongodb/.env -f infrastructure/mongodb/docker-compose.yml
COMPOSE_REDIS        := docker compose -p redis -f infrastructure/redis/docker-compose.yml
COMPOSE_BACKEND      := docker compose -p linker -f backend/build/docker-compose.yml
BACKEND_URL          := http://localhost:10000
NETWORK              := linker
FRONTEND_PROJECT     := linker-frontend
COMPOSE_FRONTEND     := docker compose -p $(FRONTEND_PROJECT) -f frontend/build/docker-compose.yml
COMPOSE_FRONTEND_TST := docker compose -p $(FRONTEND_PROJECT)-test -f frontend/build/docker-compose.test.yml
# One-shot runner: --rm so nothing is left behind. Targets run FRONTEND_TEST_BUILD
# first, so a changed package-lock.json is picked up.
RUN_FRONTEND         := $(COMPOSE_FRONTEND_TST) run --rm frontend-test
FRONTEND_TEST        := npm run test
FRONTEND_LINT        := npm run lint
# FRONTEND_FMT  := <no formatter wired yet — prettier not in package.json>
FRONTEND_URL         := http://localhost:13000

.DEFAULT_GOAL := help
.PHONY: help up up-frontend up-backend down restart ps logs build rebuild \
        up-infra need-env sh-frontend sh-backend test test-frontend test-backend e2e \
        lint lint-frontend lint-backend fmt check migrate clean network

help: ## Show available targets
	@grep -hE '^[a-zA-Z0-9_-]+:.*## ' $(MAKEFILE_LIST) \
	  | awk 'BEGIN{FS=":.*?## "}{printf "  \033[36m%-16s\033[0m %s\n", $$1, $$2}'

## --- run ---------------------------------------------------------------

up: up-backend up-frontend ## Start the full stack (detached)

up-frontend: network ## Start only the frontend and what it depends on
	$(COMPOSE_FRONTEND) up -d --build
	@echo "frontend: $(FRONTEND_URL)"

up-backend: up-infra ## Start only the backend and what it depends on
	$(COMPOSE_BACKEND) up -d --build
	@echo "backend: $(BACKEND_URL)"

up-infra: need-env network ## Start MinIO, MongoDB and Redis, and create the storage bucket
	$(COMPOSE_MONGO) up -d
	$(COMPOSE_REDIS) up -d
	$(COMPOSE_MINIO) up -d
	@n=0; until docker exec minio mc ready local >/dev/null 2>&1; do \
	  n=$$((n+1)); [ $$n -lt 60 ] || { echo "minio is not ready after 60 s"; exit 1; }; sleep 1; \
	done
	docker exec minio bash /minio/setup.sh

# By project name only, so it works without the .env files.
down: ## Stop the stack, keep volumes
	docker compose -p $(FRONTEND_PROJECT) down
	@for p in linker minio redis mongodb; do docker compose -p $$p down || exit 1; done

restart: down up ## Restart the full stack

ps: ## Show container status
	docker ps -a --filter network=$(NETWORK)

logs: ## Tail logs from all containers (make logs S=<container> for one)
	@trap 'kill $$(jobs -p) 2>/dev/null' INT TERM; \
	for c in $(or $(S),$$(docker ps --filter network=$(NETWORK) --format "{{.Names}}")); do \
	  docker logs -f --tail 50 $$c 2>&1 | sed "s/^/$$c | /" & \
	done; wait

## --- build -------------------------------------------------------------

build: ## Build the production images
	docker build $(BUILD_FLAGS) -f backend/build/Dockerfile --target production -t file-linker-backend:local backend
	docker build $(BUILD_FLAGS) -f frontend/build/Dockerfile.prod -t file-linker-frontend:local frontend

rebuild: ## Rebuild the production images from scratch
	$(MAKE) build BUILD_FLAGS="--no-cache"

sh-frontend: ## Shell into the frontend container
	@if [ -n "$$($(COMPOSE_FRONTEND) ps -q file-linker-frontend 2>/dev/null)" ]; then \
	  $(COMPOSE_FRONTEND) exec file-linker-frontend sh; \
	else \
	  echo "frontend is not running — opening a one-shot container instead"; \
	  $(FRONTEND_TEST_BUILD) && $(RUN_FRONTEND) sh; \
	fi

sh-backend: ## Shell into the backend container (make up-backend first)
	$(COMPOSE_BACKEND) exec file-linker sh

## --- verify ------------------------------------------------------------

test: test-frontend test-backend ## Run every test suite

test-frontend: ## Run frontend tests in its container
	$(FRONTEND_TEST_BUILD)
	$(RUN_FRONTEND) $(FRONTEND_TEST)

test-backend: ## Run backend tests (pytest) in its container
	$(BACKEND_TEST_BUILD)
	docker run --rm $(BACKEND_TEST_IMAGE) .venv/bin/pytest

# Starts the frontend only, for flows that need no API. Run `make up` first
# when they do. Then point the Playwright MCP at $(FRONTEND_URL).
e2e: up-frontend ## Bring the stack up for browser E2E (driven via the Playwright MCP)
	@echo "E2E target: $(FRONTEND_URL) — drive it with the Playwright MCP"
	@echo "backend/infra not included: run 'make up' if the flow needs them"

lint: lint-frontend lint-backend ## Lint every component

lint-frontend: ## Lint the frontend (ESLint) and check the production build, in containers
	$(FRONTEND_TEST_BUILD)
	$(RUN_FRONTEND) $(FRONTEND_LINT)
	docker run --rm $(FRONTEND_TEST_IMAGE) npm run build

lint-backend: ## Lint + typecheck the backend (ruff, mypy) in its container
	$(BACKEND_TEST_BUILD)
	docker run --rm $(BACKEND_TEST_IMAGE) sh -c ".venv/bin/ruff check . && .venv/bin/mypy ."

fmt: ## Format all code in place (ruff format; ESLint --fix)
	$(BACKEND_TEST_BUILD)
	docker run --rm -v "$(CURDIR)/backend/app/src:/app/src" -v "$(CURDIR)/backend/app/main.py:/app/main.py" \
	  -v "$(CURDIR)/backend/tests:/app/tests" $(BACKEND_TEST_IMAGE) .venv/bin/ruff format --no-cache src tests main.py
	$(FRONTEND_TEST_BUILD)
	$(RUN_FRONTEND) $(FRONTEND_LINT) -- --fix

check: lint test ## Full pre-PR gate — must be green before a PR is opened

## --- data --------------------------------------------------------------

migrate: ## Apply database migrations (none exist: MongoDB, no schema migrations)
	@echo "migrate: this project has no migrations" && exit 1

clean: need-env ## Stop everything and delete volumes (destroys local data)
	$(COMPOSE_FRONTEND) down -v
	$(COMPOSE_BACKEND) down -v
	$(COMPOSE_MINIO) down -v
	$(COMPOSE_REDIS) down -v
	$(COMPOSE_MONGO) down -v

## --- internal ----------------------------------------------------------

need-env:
	@ok=1; for d in infrastructure/minio infrastructure/mongodb backend/build frontend/build; do \
	  [ -f $$d/.env ] || { echo "missing $$d/.env — copy $$d/.env.example and fill it in"; ok=0; }; \
	done; [ $$ok = 1 ]

# The components share one external docker network so each can be started on
# its own and still reach the others. Creating it is idempotent.
network:
	@docker network inspect $(NETWORK) >/dev/null 2>&1 || docker network create $(NETWORK)
