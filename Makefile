COMPOSE := docker compose

.PHONY: build up down restart logs shell clean

build:
	$(COMPOSE) build

up:
	$(COMPOSE) up -d
	@echo "Dashboard → http://localhost:3000"

down:
	$(COMPOSE) down

restart:
	$(COMPOSE) restart
	@echo "Restarted → http://localhost:3000"

logs:
	$(COMPOSE) logs -f

logs-backend:
	$(COMPOSE) logs -f backend

shell-backend:
	docker exec -it hijra-backend bash

clean:
	$(COMPOSE) down --rmi local --volumes --remove-orphans

# Utilities (run outside Docker, needs .venv)
export-edl:
	python resolve_export.py --approved approved/ --out exports/resolve/

assemble:
	python assemble.py

test:
	python -m pytest tests/ -v
