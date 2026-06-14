COMPOSE := docker compose
IMAGE   := hijra-video-pipeline:latest
NAME    := hijra-pipeline

.PHONY: build run deploy restart stop logs shell clean

build:
	$(COMPOSE) build

run:
	$(COMPOSE) up -d
	@echo "Dashboard → http://localhost:8501"

deploy: build run

restart:
	$(COMPOSE) restart
	@echo "Restarted. Dashboard → http://localhost:8501"

stop:
	$(COMPOSE) down

logs:
	$(COMPOSE) logs -f

shell:
	docker exec -it $(NAME) bash

clean:
	$(COMPOSE) down --rmi local --volumes --remove-orphans
