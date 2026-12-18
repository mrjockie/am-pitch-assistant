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
