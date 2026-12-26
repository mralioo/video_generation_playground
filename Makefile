COMPOSE := docker compose
SERVICES := studio-api media generation voice motion agents frontend postgres

.PHONY: help build up down restart ps logs $(addprefix logs-,$(SERVICES)) contracts db dev install clean test

help:
	@echo "make up            build + start the whole stack → http://localhost:3000"
	@echo "make logs[-svc]    follow logs (svc: $(SERVICES))"
	@echo "make test          run the tests in the media image"
	@echo "make contracts     re-export JSON Schemas from packages/studio_core"
	@echo "make install       local dev deps (.venv + node_modules)"
	@echo "make db / make dev run locally without Docker (Postgres in a container)"

build:
	$(COMPOSE) build

up:
	$(COMPOSE) up -d --build
	@echo "Montage Studio → http://localhost:$${STUDIO_PORT:-3000}"

down:
	$(COMPOSE) down

restart:
	$(COMPOSE) restart

ps:
	$(COMPOSE) ps

logs:
	$(COMPOSE) logs -f

$(addprefix logs-,$(SERVICES)):
	$(COMPOSE) logs -f $(@:logs-%=%)

# The published language: Pydantic models → contracts/schema/*.schema.json (used by the Node services)
contracts:
	.venv/bin/python -m studio_core.export_schemas contracts/schema

install:
	python3 -m venv .venv
	.venv/bin/pip install -e packages/studio_core
	.venv/bin/pip install -r services/studio-api/requirements.txt -r services/media/requirements.txt \
		-r services/generation/requirements.txt -r services/voice/requirements.txt
	cd services/motion && npm install --install-links && npx playwright install chromium-headless-shell
	cd services/agents && npm install --install-links

# In the media image, because ffmpeg and OpenCV are there. Measures too that no camera shakes.
test:
	docker build -q -t montage-studio/media:test -f services/media/Dockerfile .
	printf 'FROM montage-studio/media:test\nRUN pip install -q --no-cache-dir pytest pytest-xdist\n' | docker build -q -t montage-studio/tests -
	docker run --rm --entrypoint python -v "$(CURDIR)":/src:ro -w /src -e PYTHONDONTWRITEBYTECODE=1 montage-studio/tests -m pytest -q -n 4 -p no:cacheprovider tests

db:
	docker run -d --name montage-pg -e POSTGRES_USER=studio -e POSTGRES_PASSWORD=studio -e POSTGRES_DB=studio \
		-p 55432:5432 -v montage-pgdata:/var/lib/postgresql/data postgres:16-alpine

dev:
	./scripts/dev.sh

clean:
	$(COMPOSE) down --rmi local --volumes --remove-orphans
