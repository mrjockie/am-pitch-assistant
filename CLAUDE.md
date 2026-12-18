# CLAUDE.md — AM Pitch Assistant

Project context, decisions and conventions for future sessions. Keep this file current: update
"Status", "Decisions" and "Assumptions" whenever they change.

## What this is

A sales-enablement web tool for Telkomsel Account Managers (AMs). It takes an AM from
"client name" → validated problem statements → one tailored, integrated solution → pitch deck + pitching
script, **grounded only in the official product sales toolkits** uploaded by the product team.

Owner: VP Data Solution & Digital Financial Services. UI language: English. Client-facing outputs:
Bahasa Indonesia (default) or English.

## Status (phased delivery)

| Phase | Scope | Status |
|---|---|---|
| 1 Foundation | Auth + roles, toolkit upload/ingestion, tagging, versioning/expiry, hybrid search, ask-the-KB, glossary, templates, jobs, LLM audit log | **Done** |
| 2 Research & confirmation | Pitch projects, client research (web search), problem statements with sources, solution mapping with citations, confirmation UI, feedback store, version history | **Done** |
| 3 Solution + outputs | Integrated solution, PPTX deck (main + appendix, speaker notes), script DOCX/PDF, slide/section regeneration, ID/EN switch | **Done** |
| 4 Opportunity radar | Procurement + public-signal connectors, discovery mode, relevance scoring, saved searches, alerts | **Done** |
| 5 Learning & management | Win/loss tagging, output ratings + learning loop, manager dashboard, usage analytics, prompt quality | **Done** |

## Architecture

```
frontend/  Next.js 16 (App Router, TS, Tailwind v4). Client components call same-origin /api/*,
           rewritten to the FastAPI backend (next.config.ts, BACKEND_URL baked in at build time).
backend/   FastAPI + SQLAlchemy 2 + Alembic. One Python package for API and worker.
  app/api/        routers (auth, users, toolkits, kb, glossary, templates, admin, projects, pitch, radar + notifications,
                  learning: outcome, ratings, analytics)
  app/services/   ingest/ (parsers, chunking, thumbnails, pipeline), search.py, qa.py, glossary.py,
                  embeddings.py, storage.py, llm/ (client, prompts, redact, schemas, fake),
                  projects/ (workflow, research, mapping, snapshots),
                  pitch/ (context, grounding, generate, render),
                  radar/ (connectors, run, scoring), learning.py, usage.py, analytics.py
  app/worker/     Postgres job queue (SELECT … FOR UPDATE SKIP LOCKED) + worker loop (also the radar scheduler)
  alembic/        migrations (one per phase: 0001_phase_1_foundation, …)
prompts/   Versioned LLM prompt templates (*.md with YAML front-matter). Product team edits these.
seed/      Fictional demo toolkits (+ generate_seed.py), glossary.csv, clients/*.json (canned offline research
           for the fictional client PT Maju Bersama Finance), radar/signals.json (fictional tenders/news; dates relative
           to the run date). ALL DUMMY DATA.
docker-compose.yml  db (pgvector), embeddings (TEI bge-m3, profile "tei"), api, worker, web
```

Data flow (Phase 1): upload → `toolkit_versions` row + file in storage → `ingest_toolkit_version` job →
parse (page/slide/sheet/heading kept) → chunk (never crosses a location) → embed (`Product:/Section:` header
+ text) → slide PNGs via LibreOffice → tag suggestion (fast model) → publish (new version current, old archived).

Data flow (Phase 2): create project → `research_project` job →
1. `client_research` (strong + server-side `web_search_20260318`, pause_turn resumed ≤5×) → notes; only URLs the
   search tool actually returned become sources `S1..Sn`, and cited text gets `[S#]` markers
   (`llm/client.py::build_research_notes`);
2. `problem_statements` (strong, structured) → overview, industry context, problems citing S-ids;
3. code validation: unknown S-ids removed, AI problems with no valid source dropped, near-duplicates of earlier
   "served"/"not relevant" feedback or existing problems dropped (all recorded in `research.dropped`);
4. `solution_mapping` (strong, structured, ≤6 problems per call): each problem sees only its own retrieved passages
   (query = statement + persona + industry + glossary translations); product = cited chunk's toolkit; no valid
   citation → gap. Citations are snapshotted (label + excerpt) so they survive later toolkit versions.
Status machine in `services/projects/workflow.py`:
`draft → researching → awaiting_confirmation ⇄ confirmed`, `researching → research_failed → researching`,
`awaiting_confirmation → researching` (re-run keeps AM-written and decided problems, replaces undecided AI ones).
Confirm writes `client_feedback` (served / not relevant) used by later research on the same client
(any decision) and industry (not relevant only). A snapshot is stored after research, confirm and restore.

Data flow (Phase 3): confirmed project → `generate_pitch` job → `pitch/context.py` collects ONLY relevant problems
(Q#), their external sources (S#, numbered as in the UI) and passages of the selected products (P#: mapping
citations + 3 extra passages per product for roadmap/impact/privacy). Served / not-relevant problems, competitor
names, reasons and meeting notes are never put in a context. Then `integrated_solution` → `deck_content`
(10/12/15 main slides for 15/30/45 min) → `pitch_script`, all strong + structured. `pitch/grounding.py` then
removes unknown ids, removes components that are not selected products, labels unsupported outcomes as
assumptions, drops durations without a source, marks uncited %/money figures "to be validated", strips inline
[P#]-style ids, removes sentences with competitor names / "already served" wording, and reports glossary misses.
The appendix (official toolkit slide images, external sources with retrieval dates, assumptions) is built in code.
Each change (regenerate slide, regenerate script part, manual edit, translate, restore) saves a new full
`pitch_drafts` version; files (PPTX / DOCX / PDF) are rendered on download from the stored JSON.

Data flow (Phase 4): saved `radar_searches` (mode `client` = watch one client, `discovery` = keywords/industry;
optional signal types; schedule off/daily/weekly; alert threshold) → `radar_run` job (on create, "Run now", or
queued by the worker's scheduler every SCHEDULER_INTERVAL_SECONDS when `next_run_at` has passed) →
1. each connector in RADAR_CONNECTORS returns notes with `[S#]` markers + its real sources
   (`radar/connectors.py`): `web_search` = `radar_search` prompt with the web search tool restricted to
   RADAR_ALLOWED_DOMAINS; `feeds` = RSS/Atom URLs in RADAR_FEEDS (defusedxml), filtered by the search terms;
2. `radar_signals` (fast, structured) extracts signals citing S-ids;
3. code validation (`run.py::validate_signals`): no valid S-id → dropped; deadline/value kept only if they
   appear in the cited source lines; type normalised and filtered; one signal per URL (`url_hash`), URLs seen
   in earlier runs are skipped;
4. `signal_mapping` (fast, ≤8 signals/call) on retrieved toolkit passages; product = cited chunk's toolkit;
5. `radar/scoring.py` score 0–100 = fit 55 + type 20 + recency 15 + deadline 10 (breakdown stored and shown);
6. one in-app `notifications` row per run for new signals ≥ the threshold that are not closed.
Signals are triaged (new / saved / dismissed) or converted: "Create pitch project" makes a project
(client = organisation, signal + URL in meeting notes) and starts Phase 2 research.

## Conventions

- **Grounding is enforced in code, not only in prompts.** LLM citations are validated against the passages
  actually retrieved (`services/qa.py::validate_citations`); an answer that claims to be found without a valid
  citation is withheld. Phase 2/3 generators must follow the same pattern (cite chunk ids from the retrieved set).
- **Every LLM call goes through `services/llm/client.py::LLMClient.structured`** (or `.web_research` for
  web-search prompts): versioned prompt file → model
  by tier (`fast`/`strong` from config) → Pydantic-validated JSON (`messages.parse`) → PII-masked row in `llm_calls`.
  Never call the Anthropic SDK directly elsewhere. New prompt = new `prompts/<name>.md` + schema in `llm/schemas.py`
  + handler in `llm/fake.py` (so tests and offline demos keep working).
- Bump a prompt's `version` whenever its wording changes (the version is logged with each call).
- Models live in config (`LLM_MODEL_STRONG`, `LLM_MODEL_FAST`), never in code. Strong-tier calls on models that
  support it use server-side refusal fallbacks (`fallbacks="default"`, beta `server-side-fallback-2026-07-01`).
- Retrieval hard filters (always): current version, status ready, toolkit not retired, `valid_until` null or ≥ today.
- Long work runs as a job (`worker/queue.py`: `@handler("type")`, `enqueue()`); register the module in
  `worker/registry.py`. Handlers report progress via `ctx.progress()`.
- Storage keys are relative paths (`services/storage.py`) so storage can move to S3/MinIO later.
- Auth: JWT in httpOnly cookie `am_session` (or Bearer header). Use `require_admin` / `require_roles(...)` /
  `require_any` dependencies on every route. Roles: `admin`, `am`, `manager`.
- Frontend: pages are client components; dynamic routes use the Next 16 pattern
  `<Suspense>{params.then(({id}) => <ClientView id={id}/>)}</Suspense>`. Read
  `frontend/node_modules/next/dist/docs/` before using Next APIs — this Next version differs from older ones.
  Login/logout use full page loads on purpose (Next keeps client state of visited routes; a new session must
  not see the previous user's data).
- Tests: `backend/tests`, run offline (fake LLM + hash embedder) against a real Postgres (`am_pitch_test`).
  Write tests for ingestion, retrieval, workflow state transitions and generation logic.
- Commit messages: imperative summary line, short body explaining why.

## How to run

- Docker: `cp .env.example .env` (set `JWT_SECRET`, `ANTHROPIC_API_KEY`) → `docker compose up -d --build` →
  `docker compose exec api python -m app.cli seed` → http://localhost:3000 (admin@example.com / admin123,
  am@example.com / am123456).
- Offline demo without API key or model download: `.env` with `LLM_PROVIDER=fake`, `EMBEDDINGS_PROVIDER=hash`,
  no `COMPOSE_PROFILES`.
- Tests: `docker compose up -d db` then `cd backend && pytest` (creates/uses database `am_pitch_test`;
  create it once: `docker compose exec db createdb -U am am_pitch_test`).
- See README.md for the non-Docker dev loop.
- Production (internal server, HTTPS): DEPLOYMENT.md → `make prod-up`, `make prod-user`, `make prod-backup`.
  Tested here: image build, HTTPS + redirect, headers, docs off, secure cookie, throttle, user creation,
  password change, backup and restore.

Data flow (Phase 5): on a confirmed project the AM records the outcome (`open → pitched → won | lost |
no_decision`, reason category, deal value, optional competitor/note; `PUT /api/projects/{id}/outcome`). The products
in the pitch are frozen in `outcome_products` at that moment. AMs rate research / solution / deck / script
("Was this useful?" + optional comment); each rating copies the prompt versions stored with the research
(`research.prompt_versions`) or draft (`pitch_drafts.prompt_versions`). Learning loop (`services/learning.py`):
`build_context` adds `lessons` from won/lost projects in the same industry or for the same client (counts, product
names, reason categories → fixed guidance, plus recent "not useful" comments with competitor names scrubbed) to
`integrated_solution`, `deck_content` and `pitch_script` (v1.1.0). Free-text outcome notes, values and competitor
names are never put in prompts. `usage_events` (ids + small enums only) are written by the API at key actions.
`/api/analytics/overview` computes funnel, outcomes, per-AM, per-product, loss reasons, product gaps, radar
conversion, weekly usage and rating satisfaction on demand; AMs are always scoped to themselves.
`/api/analytics/prompts` (admin) joins ratings with LLM-call health per prompt version.

## Decisions (with reasons)

1. **Postgres job queue instead of Redis/Celery** — one less service on the internal cloud; volume is small.
2. **Local embeddings (TEI + BAAI/bge-m3, 1024-dim)** — strong on Bahasa Indonesia; toolkit text never leaves the
   network for indexing. `hash` embedder is an offline fallback (keyword overlap only) used by tests.
3. **Hybrid retrieval (pgvector cosine + Postgres `simple` full-text, merged by RRF k=60)** — vectors for meaning
   across ID/EN; full-text for exact product names and acronyms. `simple` config because Postgres has no
   Indonesian stemmer.
4. **Light parsers (PyMuPDF, python-pptx, python-docx, openpyxl) instead of `unstructured`** — faster install,
   exact page/slide/sheet locations for citations.
5. **Slide images via LibreOffice → PDF → PyMuPDF PNG** — enables reusing official slides in deck appendices
   (Phase 3) and previews now. Best-effort: ingestion continues without it.
6. **Structured outputs with Pydantic (`client.messages.parse`)** — schema-validated JSON for every LLM output.
7. **Anthropic API direct for now, provider behind `LLMClient`** — Bedrock/Vertex (Indonesia/Singapore region)
   can be added later without touching services.
8. **Backend image on Ubuntu 24.04** — LTS base with Python 3.12 and LibreOffice from the same package source.
9. **Neutral web UI with a red accent; no Telkomsel logo/brand assets copied** — official branding enters via the
   admin-uploaded master template used for decks.
10. **Two-step research (web-search notes → structured problems) instead of one call** — web-search citations
    and structured JSON output cannot be combined in one request, and two steps let code check every source id
    against real search results.
11. **Glossary-based query expansion for mapping** — toolkits are in ID or EN; full-text search (and the offline
    embedder) cannot match across languages, so glossary translations are added to mapping queries and shown to
    the model. Admins improve cross-language matching by adding glossary terms.
12. **Products added by hand still carry citations** — the best passages of that toolkit for the problem are
    attached; a product without a searchable toolkit cannot be added.
13. **Files rendered on download, content stored as JSON versions** — edits and partial regeneration never leave
    stale files; every change is a new version the AM can restore.
14. **Deterministic appendix** — official toolkit slides (rendered images), sources and assumptions are assembled
    in code, so the appendix cannot contain invented content.
15. **Script PDF via PyMuPDF Story (HTML → PDF)** — no LibreOffice dependency for the script; PPTX stays editable.
16. **Language switch = translation of the current version** (`translate_draft`, glossary-guided), so the AM's
    edits are kept; ids and structure are copied from the original in code.
17. **Radar connectors produce the same "notes + real sources" shape as client research** — one validation path
    for every source (web search, feeds, future portal scrapers), so no connector can add an unsourced signal.
18. **Score computed in code, not by the model** — explainable (breakdown in the UI), stable between runs, tested.
19. **The worker is also the scheduler** — no cron service on the internal cloud; `next_run_at` is moved forward
    when a run is queued, and a search never has two queued runs.
20. **Lessons use categories, not free text** — loss reasons map to fixed guidance, so a deal note such as "lost to
    X at Rp 2 M" can never leak into a client-facing pitch; only AM rating comments are reused, scrubbed.
21. **Analytics computed on read from the operational tables** — no reporting store to sync at pilot scale; add
    materialised views if the dashboard gets slow.
22. **Ratings tied to prompt versions** — the product team can compare a prompt edit before and after.
23. **Production = base compose + `docker-compose.prod.yml` + Caddy** — one HTTPS entry point, nothing else
    published; Caddy because it does TLS (company cert or its own CA) with a 20-line config and no extra tooling.
24. **Production refuses unsafe defaults** — weak JWT secret or default admin password stops the API; API docs off;
    secure cookies. Cheaper than a checklist item someone forgets.
25. **Login throttle in process** (8 failures / 15 min per e-mail and per client IP, IP from Caddy's
    X-Forwarded-For) — enough for a single-server pilot; move to the database or Redis if the API is scaled out.
27. **Codespaces demo = the normal Docker Compose stack inside Docker-in-Docker** (`.devcontainer/`), not a separate
    dev setup — what people try is what we deploy. Demo mode (fake LLM, hash embeddings) unless the user's
    Codespaces secret `ANTHROPIC_API_KEY` exists; the key stays in the environment, never in `.env`.
26. **Corporate root CA via `deploy/ca/`** — TLS-inspecting proxies are common in enterprise networks; both images
    trust any `*.crt` there for builds and for calls to the Claude API.



## Assumptions (chosen defaults; confirm or change)

- Go-live: one Linux VM (8 vCPU / 16–32 GB / 100 GB) on the intranet, reached over HTTPS 443 from intranet/VPN only;
  the Claude API (api.anthropic.com) is the only permanent outbound host and needs Security approval because
  toolkit passages and client research are sent to it. Users change their own password; no e-mail reset yet
  (admin sets a new temporary one). Backups: daily pg_dump + file archive, 14 days, copied off the server by ops.

- Pilot scale: ~10–50 AMs, 20–50 toolkits, single server.
- Auth: email + password, admin-created accounts, no self-signup; JWT 12 h; structured for OIDC later.
- A newly processed toolkit is searchable immediately; tags are pre-filled from the AI suggestion (only empty
  fields) and marked "to confirm" until the admin confirms. Unconfirmed tags do not block retrieval.
- A new version becomes current when it finishes processing; if processing fails the old version stays current.
  Admin can roll back with "Make current".
- A new version inherits the current version's `valid_until` unless a new date is given.
- Images inside documents are counted and slides rendered, but **no OCR** yet: scanned-image PDFs fail
  ingestion with a clear message.
- Max upload 50 MB per file.
- Competitor / "already served" notes are visible only to the project's AM, managers and admins, are labelled
  "internal" in the UI, and must never reach client-facing output (Phase 3 generators must filter them out).
- Access: AMs see only their own projects; managers and admins can read all; only the owner (or an admin) edits.
- Only the client name is required. Industry and persona are optional; research fills the industry if empty.
- Problems the AM already knows (wizard) or adds later are "From AM", start as Relevant, need no web source,
  and are mapped to products automatically. AI-suggested problems cannot be deleted, only marked
  "Not relevant", so the feedback is kept.
- Confirm needs: every problem decided and at least one Relevant. Relevant problems without a product (gaps)
  are allowed and will be shown as gaps in Phase 3.
- Feedback matching across projects uses a normalised client name (lower case, without PT/Tbk/Persero).
- Research uses up to 8 web searches per run, located in Indonesia (Asia/Jakarta). Target ≥5 problems; if fewer
  survive the source checks, the UI shows a warning instead of inventing more.
- In offline mode (`LLM_PROVIDER=fake`) research is canned: the fictional seed client gets its JSON file; any other
  client gets a generic template whose sources are labelled "Offline demo … (not real research)".
- Opportunity radar: web search restricted to a default list of Indonesian procurement, regulator and business
  news domains (RADAR_ALLOWED_DOMAINS); it is **not verified here** that a parent domain such as `go.id` also covers
  its subdomains (e.g. `lpse.xyz.go.id`) — check with the real API and list subdomains if needed. RSS/Atom feeds
  are supported but none is configured by default. Portal-specific scrapers (e.g. INAPROC/LPSE) are pluggable later.
- Alerts are in-app only (bell in the sidebar), one per run, to the search owner. No e-mail/WhatsApp yet.
- One signal per source URL per search. Dates in feeds/notes without a day are ignored.
- A tender whose deadline has passed stays visible as "Closed" with 0 deadline points and never triggers an alert.
- Radar access follows projects: AMs see their own searches, managers/admins read all, owner (or admin) changes.
- New searches default to weekly checks, alert threshold 60, and run immediately.
- Converting a signal creates a project in Bahasa Indonesia, 30 minutes; the AM can edit details afterwards.
- Outcomes can be recorded only on confirmed projects; "lost" needs a reason. One outcome per project (the latest
  wins); deal value is in IDR, entered in millions in the UI.
- Lessons come from up to 50 earlier won/lost projects in the same industry (case-insensitive exact match) or
  for the same client, all AMs together. No time decay yet.
- Managers and admins see all AMs; an AM sees only their own dashboard ("My results"). Deal values and
  competitor notes are internal and never appear in outputs.
- The funnel counts each stage on its own (a deal pitched with an outside deck still counts as pitched).
- Usage analytics store no content and no IP/user-agent; retention is unlimited for now.
- `python -m app.cli seed` adds a second demo AM and 9 fictional closed/open deals ("[Demo history]") so the
  dashboard is not empty.
- TEI image tag `cpu-1.8` could not be verified from the build environment; override with `TEI_IMAGE` if needed.
- Pitch generation needs a confirmed project. Reopening and re-confirming marks existing drafts "outdated"
  (they stay viewable); the AM regenerates when ready.
- Main slide targets: 10 / 12 / 15 slides for 15 / 30 / 45 minutes; the script uses ~85% of the slot for talk time.
- The script (DOCX/PDF) is an internal AM document; it lists toolkit references but never competitor notes.
- Only main slides can be edited or regenerated; the appendix is rebuilt automatically each version.
- Up to 2 official toolkit slide images per product in the appendix (slides cited first); text product slide
  if no image exists.
- If no deck template is uploaded, a neutral 16:9 template is used; the seed adds it as "Demo master template
  (neutral, replace with the official one)". The official Telkomsel master must be uploaded by an admin.
- In offline mode the "translation" only swaps glossary terms and marks titles [EN]/[ID]; real translation
  needs the Claude API.
- Seed data is fictional (products TelcoScore, LokaSight, VeriFi Identity, SMSBank Connect; client
  PT Maju Bersama Finance with example.com sources) to avoid any confusion with real intelligence.
