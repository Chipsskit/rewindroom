.DEFAULT_GOAL := help
.PHONY: help setup db api web types check check-api check-web e2e measure-rewind

help:      ## Show the commands
	@grep -E '^[a-z0-9-]+:.*##' $(MAKEFILE_LIST) | sed -E 's/:.*## /\t/' | expand -t 18

setup:     ## Install everything and create .env
	cd api && uv sync
	cd web && npm ci
	cd tools/openapi-types && npm ci
	test -f .env || cp .env.example .env

db:        ## Start Postgres in Docker
	docker compose up -d --wait db

api:       ## Start the API on http://localhost:8100
	cd api && uv run uvicorn --factory rewindroom.app:create_app --reload --port 8100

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

e2e: db    ## Browser tests against the real API and the built page
	cd web && npm run e2e
