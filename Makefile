.PHONY: help setup lint test up down smoke
help:            ## Show targets
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | awk 'BEGIN{FS=":.*?## "}{printf "%-10s %s\n",$$1,$$2}'
setup:           ## Install service dev deps
	cd services/gateway && pip install -e ".[dev]"
	cd services/api && pip install -e ".[dev]"
lint:            ## Ruff check all Python services
	ruff check services
test:            ## Run all Python tests (requires DATABASE_URL for api integration tests)
	cd services/gateway && python -m pytest
	cd services/api && python -m pytest
up:              ## Bring up the dev stack (uses host Ollama)
	docker compose up --build -d
down:            ## Tear down
	docker compose down -v
smoke:           ## Health-check all services
	curl -fsS http://127.0.0.1:8000/health && curl -fsS http://127.0.0.1:8100/health
