COMPOSE ?= $(shell if docker compose version >/dev/null 2>&1; then printf 'docker compose'; elif command -v docker-compose >/dev/null 2>&1; then printf 'docker-compose'; else printf 'docker compose'; fi)

.PHONY: help setup dev test build up down logs

help:
	@printf '%s\n' \
	  'Wise Gesture commands:' \
	  '  make setup  Install local test/build dependencies and create local config/data directory' \
	  '  make dev    Build and run the Docker stack in the foreground' \
	  '  make up     Build and start the Docker stack in the background' \
	  '  make down   Stop the Docker stack' \
	  '  make logs   Follow Docker stack logs' \
	  '  make test   Run backend tests and build the frontend' \
	  '  make build  Build Docker images'

setup:
	@test -f .env || cp .env.example .env
	@mkdir -p data/postgres
	@python3 -m venv .venv
	@.venv/bin/python -m pip install -r backend/requirements-dev.txt
	@npm --prefix frontend ci

dev:
	$(COMPOSE) up --build

test:
	(cd backend && ../.venv/bin/python -m pytest -q)
	npm --prefix frontend run build

build:
	$(COMPOSE) build

up:
	$(COMPOSE) up --build -d

down:
	$(COMPOSE) down

logs:
	$(COMPOSE) logs -f --tail=100
