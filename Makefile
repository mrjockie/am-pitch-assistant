.PHONY: up down seed logs test lint build-web

up:            ## start the full stack
	docker compose up -d --build

down:
	docker compose down

seed:          ## demo users, glossary and dummy toolkits
	docker compose exec api python -m app.cli seed

logs:
	docker compose logs -f api worker

test:          ## backend tests (needs the db service and database am_pitch_test)
	cd backend && pytest -q

lint:
	cd frontend && npm run lint && npx tsc --noEmit

build-web:
	cd frontend && npm run build

# ---------- production (see DEPLOYMENT.md)
PROD = docker compose -f docker-compose.yml -f docker-compose.prod.yml

prod-up:       ## build and start the production stack (HTTPS on 443)
	$(PROD) up -d --build

prod-down:
	$(PROD) down

prod-logs:
	$(PROD) logs -f --tail=200 api worker proxy

prod-ps:
	$(PROD) ps

prod-backup:   ## database + uploaded files into ./backups
	deploy/backup.sh

prod-user:     ## make prod-user EMAIL=a@b.c NAME="Full Name" ROLE=am PASSWORD=...
	$(PROD) exec api python -m app.cli create-user "$(EMAIL)" "$(NAME)" "$(ROLE)" "$(PASSWORD)"

prod-glossary: ## import the starter bilingual glossary (seed/glossary.csv), without demo data
	$(PROD) exec api python -m app.cli import-glossary
