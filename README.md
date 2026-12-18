# AM Pitch Assistant

Sales-enablement tool for Telkomsel Account Managers: from **client name** → validated problem statements →
one tailored, integrated solution → pitch deck + pitching script, grounded in the official product sales toolkits.

**Current status: Phase 1 (Foundation) — knowledge base.** See `CLAUDE.md` for the full roadmap, architecture
and decisions.

## What Phase 1 does

- **Sign-in with roles** — Admin / Product team, Account Manager, Manager.
- **Sales toolkit management (admin)** — upload PDF, PPTX, DOCX or XLSX; the system extracts text, tables,
  speaker notes and slide images, splits it into passages, and indexes them for search. The AI suggests product
  tags (industries, personas, use cases); the admin confirms. Version history with automatic archive and
  roll-back; a "valid until" date — expired toolkits are never used.
- **Ask the knowledge base** — ask in Bahasa Indonesia or English. Answers use only current toolkits, and every
  statement cites the toolkit page or slide. If the toolkits don't cover the question, it says so.
- **Bilingual glossary** — preferred ID/EN terms (CSV import/export) for consistent language in Phase 3 outputs.
- **Deck templates** — upload the master template; its layouts are listed for the deck generator (Phase 3).
- **Jobs & LLM log** — background job status and an audit log of every LLM call, with personal data masked.

## Quick start (Docker)

Requirements: Docker with Compose v2.

```bash
cp .env.example .env
# edit .env: set JWT_SECRET (openssl rand -hex 32) and ANTHROPIC_API_KEY
docker compose up -d --build          # first start downloads the bge-m3 embedding model (~2 GB)
docker compose exec api python -m app.cli seed    # demo users, glossary, 5 dummy toolkits
```

Open http://localhost:3000

| Role | Email | Password |
|---|---|---|
| Admin | admin@example.com | admin123 |
| Account Manager | am@example.com | am123456 |
| Manager | manager@example.com | manager123 |

Change these passwords before sharing the instance.

**Offline demo** (no API key, no model download): in `.env` set `LLM_PROVIDER=fake`, `EMBEDDINGS_PROVIDER=hash`
and remove the `COMPOSE_PROFILES` line. Answers are then simple extracts rather than Claude-written, and
search is keyword-based; everything else works the same.

## Demo script (about 10 minutes)

1. Sign in as **admin** → *Sales toolkits*: five toolkits are Ready (PDF, PPTX, DOCX, XLSX).
2. Open **LokaSight** → review the AI-suggested tags, click *Save & confirm tags*. Click *View content* to see the
   extracted passages and slide images.
3. *Upload new version* (any PPTX) → watch Queued → Processing → Ready; the new version becomes Current and the
   old one is archived. Try *Make current* to roll back.
4. Set *Valid until* to yesterday → the toolkit shows *Expired* and disappears from answers.
5. *Ask the knowledge base*: "What does VeriFi check to prevent account takeover?" and
   "Apa saja use case LokaSight untuk pemerintah daerah?" → answers with numbered sources.
6. *Jobs & LLM log*: see each prompt, its version, the model, latency and tokens (emails/phone numbers masked).
7. Sign in as the **AM**: admin menus are hidden and admin pages are refused.

## Development without Docker

```bash
# Postgres 16 with pgvector on localhost:5432 (or: docker compose up -d db)
cd backend
python3 -m venv .venv && . .venv/bin/activate && pip install -r requirements.txt
export DATABASE_URL=postgresql+psycopg://am:am@localhost:5432/am_pitch JWT_SECRET=$(openssl rand -hex 32)
alembic upgrade head
python -m app.cli seed --inline            # processes ingestion immediately
uvicorn app.main:app --reload --port 8000  # API
python -m app.worker.main                  # worker (separate terminal)

cd ../frontend && npm install && npm run dev   # http://localhost:3000
```

## Tests

```bash
docker compose up -d db
docker compose exec db createdb -U am am_pitch_test   # once
cd backend && pytest
```

Tests run offline (fake LLM, hash embeddings) and cover parsing of all four formats, chunking, auth and roles,
ingestion and versioning, expiry/retirement filters, hybrid search, citation validation, the job queue,
glossary and templates.

## Configuration

All settings come from environment variables (see `backend/app/config.py` and `.env.example`). Key ones:

| Variable | Default | Meaning |
|---|---|---|
| `LLM_PROVIDER` | `anthropic` | `anthropic` or `fake` (offline) |
| `LLM_MODEL_STRONG` | `claude-opus-5-5` | research, solution, script, answers |
| `LLM_MODEL_FAST` | `claude-haiku-5-5` | tagging, classification |
| `EMBEDDINGS_PROVIDER` | `tei` | `tei` (local bge-m3) or `hash` |
| `JWT_SECRET` | — | required, at least 32 characters |
| `MAX_UPLOAD_MB` | `50` | upload limit |

Prompts live in `prompts/*.md` and can be tuned without code changes; bump `version` when you edit one.
