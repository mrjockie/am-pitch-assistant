# AM Pitch Assistant

Sales-enablement tool for Telkomsel Account Managers: from **client name** → validated problem statements →
one tailored, integrated solution → pitch deck + pitching script, grounded in the official product sales toolkits.

**Current status: all five phases done (Phase 5: learning & management).** See `CLAUDE.md` for the full roadmap, architecture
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

## What Phase 2 adds

- **Pitch projects** — start with only a client name (optional: industry, persona/job title, meeting notes,
  problems you already know, date, output language, pitch length).
- **Client & industry research** — Claude searches the web, then writes a client overview, industry context and
  ≥5 problem statements. Each fact shows its source link and retrieval date; problems without a real source are
  removed automatically (you can see what was removed and why).
- **Solution mapping** — each problem is mapped to products from the knowledge base with toolkit citations, or
  marked as a **gap** when no toolkit fits.
- **Confirmation** — per problem: *Relevant* / *Already served* (by Telkomsel or a named competitor — internal
  only) / *Not relevant* (optional reason); edit wording, add or remove products, re-order, add your own problems.
- **Learning** — confirmed decisions are stored; the next research on the same client (or industry) avoids what
  is already served or not relevant.
- **Version history** — snapshots after research and confirmation; restore an earlier version.

## What Phase 3 adds

- **Integrated solution** — one solution built from the confirmed relevant problems and the selected products:
  components (linked to problems), how they fit together, implementation path, outcomes (from toolkit or clearly
  labelled assumptions), gaps and next steps.
- **Pitch deck (PPTX)** — 10/12/15 main slides for a 15/30/45-minute meeting, problem-first storyline, speaker
  notes, built on the admin's default master template; appendix with official toolkit slides, external sources
  (with retrieval dates) and assumptions. Citations are shown in the app, never on slides.
- **Pitching script (DOCX and PDF)** — talk track per slide with timing, opening/closing, discovery questions and
  objection handling. Internal document for the AM.
- **Change only what you need** — edit a slide, regenerate one slide with an instruction, or regenerate one
  script part; each change is a new version you can restore.
- **ID/EN switch** — translate the current version using the glossary; checks flag glossary terms not used.
- **Safety checks** — competitor names and "already served" notes are removed; uncited figures are marked
  "to be validated"; invented products and citations are removed. The checks are listed on each version.

## What Phase 4 adds

- **Opportunity radar** — saved searches that *watch a client* by name or *discover* organisations by keywords
  and industry, for tenders/procurement, regulation, expansion, digital initiatives, business news and hiring.
- **Sources you can check** — web search limited to Indonesian procurement, regulator and business-news domains
  (configurable), plus optional RSS/Atom feeds. Every signal links to its source with a retrieval date; signals
  without a real source are dropped, and a deadline or value not found in the source text is removed.
- **Relevance score (0–100)** — product fit from the knowledge base (with toolkit citations), signal type,
  recency and deadline; "Why this score?" shows the breakdown. Closed tenders are marked.
- **Saved searches and alerts** — daily/weekly checks run by the worker; new signals above your threshold
  create an alert in the sidebar bell. Save, dismiss, or turn a signal into a pitch project in one click
  (research starts automatically). "Watch this client" on a project creates a client search.

## What Phase 5 adds

- **Win/loss tagging** — on a confirmed project record Pitched / Won / Lost / No decision, the main reason, the deal
  value and (internally) the competitor. The products in the pitch are kept with the outcome.
- **Learning loop** — new pitches in the same industry (or for the same client) get short guidance from earlier
  outcomes, e.g. "lost twice on price → make commercial options and a small PoC explicit", plus AM comments on
  earlier drafts. Notes, values and competitor names are never used.
- **"Was this useful?"** on research, solution, deck and script; ratings are tied to the prompt versions.
- **Dashboard** — managers: team funnel, win rate, won/lost/open value, per-AM and per-product tables, loss
  reasons, product gaps (relevant problems without a product), radar conversion, weekly activity and ratings;
  filter by AM and period; CSV export. AMs get the same view for their own work ("My results").
- **Prompt quality (admin)** — ratings, error rate, latency and tokens per prompt version.

## Try it in GitHub Codespaces (one click)

[![Open in GitHub Codespaces](https://github.com/codespaces/badge.svg)](https://codespaces.new/mrjockie/am-pitch-assistant?ref=claude/clever-fermat-37d5vd)

Builds and starts everything with demo data (about 10 minutes the first time), then opens the app on port 3000.
Offline demo mode unless you add a Codespaces secret `ANTHROPIC_API_KEY`. Fictional data only: a codespace runs
on GitHub's cloud, not on the Telkomsel network. Details: [.devcontainer/README.md](.devcontainer/README.md).

## Run it on a Windows laptop

Install **Docker Desktop** (WSL 2 backend) and **Git for Windows**, then in **Git Bash**:

```bash
git clone -b claude/clever-fermat-37d5vd https://github.com/mrjockie/am-pitch-assistant.git
cd am-pitch-assistant
bash .devcontainer/setup.sh      # same script as Codespaces: demo .env, build, start, demo data
```

Open http://localhost:3000. Stop with `docker compose stop`, start again with `docker compose up -d`.
Step-by-step guide with troubleshooting: [WINDOWS.md](WINDOWS.md).

## Going live

To run it on an internal server for the admin and Account Managers (HTTPS, real users, backups), follow
**[DEPLOYMENT.md](DEPLOYMENT.md)**. Short version: fill in `.env` → `make prod-up` → admin signs in, changes password,
uploads template + toolkits, creates users (`make prod-user …`) → daily `make prod-backup`.

## Quick start (Docker)

Requirements: Docker with Compose v2.

```bash
cp .env.example .env
# edit .env: set JWT_SECRET (openssl rand -hex 32) and ANTHROPIC_API_KEY
docker compose up -d --build          # first start downloads the bge-m3 embedding model (~2 GB)
docker compose exec api python -m app.cli seed    # demo users, glossary, 5 dummy toolkits, radar + deal history
```

Open http://localhost:3000

| Role | Email | Password |
|---|---|---|
| Admin | admin@example.com | admin123 |
| Account Manager | am@example.com | am123456 |
| Account Manager (2nd, demo history) | am2@example.com | am234567 |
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

Phase 2 (about 10 minutes, as the AM):

8. *Pitch projects* → *New pitch project* → client **PT Maju Bersama Finance** (fictional; persona e.g.
   "Chief Risk Officer (CRO)") → *Start research*. Progress is shown while the job runs.
9. Review: client overview and industry context with numbered sources, 7 problem statements with evidence,
   persona relevance and sources (link + retrieval date); each mapped to products (TelcoScore, VeriFi Identity,
   LokaSight, SMSBank Connect) with *Show toolkit citations*, and one **gap** (core-system migration).
10. Decide: mark most *Relevant*; mark the OTP problem *Already served* by a competitor ("Operator B"); mark the
    core-system problem *Not relevant* with a reason. Edit a wording, move a problem up, add your own problem
    ("Detect SIM swap before approving high-value loan disbursement") and watch it map to VeriFi Identity.
11. *Confirm problems & solutions* → *Version history* shows each saved version.
12. Create a second project for "PT. Maju Bersama Finance Tbk": research now skips the OTP problem
    (feedback learned from step 10).
13. Sign in as the **manager**: all projects are visible read-only.

Phase 3 (about 10 minutes, as the AM, continuing from step 11):

14. On the confirmed project click *Open pitch* → *Generate pitch* (Bahasa Indonesia). Review the *Slides* tab:
    12 main slides + appendix (official LokaSight slides, sources, assumptions); open *Show sources* on a slide.
15. *Regenerate* slide 2 with "make it shorter"; *Edit* the title slide; see v2 and v3 in the version list.
16. *Pitching script* tab: timing per slide, discovery questions, objections; regenerate the opening.
17. *Switch to English* → a translated version v4/v5.
18. Download the deck (PPTX) and the script (DOCX, PDF). The competitor named in Phase 2 appears nowhere.
19. Admin → *Deck templates*: upload the official master (.pptx or .potx) and make it the default; regenerate.

Phase 4 (about 5 minutes, as the AM; the seed adds two demo discovery searches that the worker runs at start):

20. The sidebar *Alerts* bell shows 2 alerts → open "4 new opportunities — Discover: fraud & identity in finance".
21. Open *Why this score?* and the toolkit citations on the top signal; *Save* one signal, *Dismiss* another;
    check the *Saved* and *Dismissed* tabs.
22. *Opportunity radar* → *New search* → *Watch a client*: **PT Maju Bersama Finance** → *Save and run now*.
    The top signal is a (fictional) RFP with deadline and value, matched to TelcoScore with a strong fit.
23. *Create pitch project* on that RFP (persona e.g. CRO) → the project opens and research starts; the signal
    shows *Pitch project* on the radar.
24. On any project, *Watch this client* opens the same form pre-filled.

Phase 5 (about 5 minutes; the seed adds a second AM and fictional deal history):

25. As the AM, on a confirmed project: rate the research (*Was this research useful?*), then in *Deal outcome*
    choose *Lost*, reason *Price / commercial terms*, value 2500 → *Save outcome*.
26. *Open pitch* → generate → rate the deck *No* with a comment. Generate a pitch for another Multifinance client:
    the *Jobs & LLM log* (admin) shows the lessons block in the solution prompt.
27. *Dashboard* (AM) shows "My results" only.
28. Sign in as the **manager** → *Dashboard*: team funnel, AM and product tables, loss reasons, product gaps;
    click an AM to filter; *Export CSV*.
29. Sign in as **admin** → *Prompt quality*: ratings and call health per prompt version.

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
glossary and templates; and for Phase 2 the project state machine, decision rules, source validation
(no invented sources), mapping citation validation, gaps, feedback reuse, re-runs, access rules, snapshots and the
web-search pause/resume loop (with a mocked SDK); and for Phase 3 the solution/deck/script grounding checks,
confidentiality filter, slide counts and timing, regeneration, editing, translation, version restore, access
rules, template (.pptx/.potx) use, official slide images in the appendix and the PPTX/DOCX/PDF files; and for
Phase 4 the score formula, signal source/figure validation, RSS/Atom parsing and filtering, de-duplication across
runs, alerts, triage, conversion to a project, the scheduler, failed sources, access rules and the domain filter
passed to the web search tool; and for Phase 5 outcome rules, ratings with prompt versions, lessons reaching the
prompts without leaking notes or competitors, usage events without content, dashboard figures and scoping, CSV
export, product gaps, prompt quality and the demo-history seed.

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
| `RADAR_CONNECTORS` | `web_search,feeds` (if empty) | radar sources to run |
| `RADAR_ALLOWED_DOMAINS` | Indonesian procurement / regulator / news list (if empty) | domains the radar web search may use; empty never means "all" |
| `RADAR_FEEDS` | empty | comma-separated RSS/Atom URLs (e.g. procurement or news feeds) |
| `SCHEDULER_INTERVAL_SECONDS` | `60` | how often the worker queues due radar searches |

Prompts live in `prompts/*.md` and can be tuned without code changes; bump `version` when you edit one.
