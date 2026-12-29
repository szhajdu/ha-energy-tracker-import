# All tools run in containers (see compose.yaml), so only Docker is needed.
# Options for pytest: make test ARGS="-k token"
ARGS ?=

COMPOSE = docker compose
DEV = $(COMPOSE) run --rm -T dev uv run

.DEFAULT_GOAL := help
.PHONY: help check lint types test hassfest format update up restart logs down

help: ## Show this list
	@awk -F ':.*## ' '/^[a-z]+:.*## / { printf "make %-10s %s\n", $$1, $$2 }' $(MAKEFILE_LIST)

check: lint types test hassfest ## Run everything that runs on GitHub

lint: ## Check style and formatting
	$(DEV) ruff check
	$(DEV) ruff format --check

types: ## Check types
	$(DEV) mypy

test: ## Run the tests
	$(DEV) pytest $(ARGS)

hassfest: ## Run Home Assistant's own checks
	$(COMPOSE) run --rm -T hassfest

format: ## Fix style and formatting
	$(DEV) ruff check --fix
	$(DEV) ruff format

update: ## Update the locked dependencies
	$(COMPOSE) run --rm -T dev uv lock --upgrade

up: ## Start a Home Assistant to try it: http://localhost:8124
	$(COMPOSE) up -d homeassistant

restart: ## Load code changes in that Home Assistant
	$(COMPOSE) restart homeassistant

logs: ## Follow its log
	$(COMPOSE) logs -f homeassistant

down: ## Stop it, its data is kept
	$(COMPOSE) down
