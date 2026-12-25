.DEFAULT_GOAL := help
.PHONY: help setup db api api-neon web types check check-api check-web e2e e2e-live measure-live demo shared-history measure-rewind eval-record eval-measure eval-gate capture-run measure-web

help:      ## Show the commands
	@grep -E '^[a-z0-9-]+:.*##' $(MAKEFILE_LIST) | sed -E 's/:.*## /\t/' | expand -t 18

setup:     ## Install everything and create .env
	cd api && uv sync
	cd web && npm ci
	cd tools/openapi-types && npm ci
	test -f .env || cp .env.example .env

db:        ## Start Postgres in Docker
	docker compose up -d --wait db

# The direct address: the API has its own pool, and it uses locks that a pooler would break.
api-neon:  ## Like `make api`, with the live Neon database instead of Docker. Pauses live runs, so not after the launch
	cd api && REWINDROOM_DATABASE_URL="$$(sed -n 's/^DATABASE_URL_UNPOOLED=//p' ../.env | tr -d '"')" uv run uvicorn --factory rewindroom.app:create_app --port 8100

api:       ## Start the API on http://localhost:8100
	cd api && uv run uvicorn --factory rewindroom.app:create_app --reload --port 8100

demo: db   ## Like `make api`, with a scripted stand-in instead of an AI. No key needed
	cd api && uv run uvicorn --factory evals.demo_app:create_demo_app --port 8100

web:       ## Start the web page on http://localhost:5173
	cd web && npm run dev

types:     ## Write the OpenAPI file and the TypeScript types from the API's code
	cd api && uv run python -m rewindroom.openapi openapi.json
	cd tools/openapi-types && npm run --silent generate

check-api:
	cd api && uv run ruff check . && uv run ruff format --check . && uv run mypy && uv run pytest

check-web:
	cd web && npm run check

check:     ## Format, lint, types, tests and build, API and web at the same time
	$(MAKE) -j2 check-api check-web

measure-rewind: db ## Rewind 100 random histories and compare the ledgers
	cd api && uv run python -m scripts.measure_rewind postgresql://rewindroom:rewindroom@localhost:5433/rewindroom_test

shared-history: db ## Write the history that the Python and the TypeScript tests both replay
	cd api && uv run python -m tests.shared_history

eval-record: db ## Run the agent once with the model from .env, save its answers and score
	cd api && uv run python -m evals.run record

eval-measure: db ## Run the agent 20 times with the model from .env, for published numbers
	cd api && uv run python -m evals.run measure

eval-gate: db ## Replay the saved answers. Fails when the agent got worse. No key needed
	cd api && uv run python -m evals.run gate

capture-run: db ## Record the run of the first screen with the model from .env
	cd api && uv run python -m evals.capture

measure-web: db ## Time the first screen, and a correction on its way to another browser
	cd web && npx playwright test -c playwright.measure.config.ts

e2e-live:  ## Browser tests against the site that is online. Uses two of the day's live runs
	cd web && npx playwright test -c playwright.live.config.ts --project tests

measure-live: ## Time the first screen of the site that is online. Uses no live run
	cd web && npx playwright test -c playwright.live.config.ts --project measure

e2e: db    ## Browser tests against the real API and the built page
	cd web && npm run e2e
