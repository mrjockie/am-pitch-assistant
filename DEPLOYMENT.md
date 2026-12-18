# Going live: AM Pitch Assistant on an internal server

This guide takes the tool from the repository to a URL that the admin and Account Managers open in their browser,
for example `https://am-pitch.telkomsel.internal`. Plan about half a day for the first install,
plus the time your security and network teams need for approvals (step 0).

```
 AM / admin browser ──HTTPS 443──▶ proxy (Caddy) ──▶ web (Next.js)
     (intranet / VPN)                      └──/api──▶ api (FastAPI) ──▶ db (Postgres + pgvector)
                                                      worker ─────────┘    embeddings (bge-m3, local)
                                                      api/worker ──HTTPS──▶ api.anthropic.com (only external call)
```

Only the `proxy` container publishes ports (80 → redirect, 443). The database, API, web app and embeddings
are reachable only inside the server's Docker network.

---

## 0. Approvals to get first (do not skip)

| Topic | What to agree | With whom |
|---|---|---|
| **Data leaving the network** | The Claude API runs outside Telkomsel. Each research, pitch and knowledge-base answer sends to it: the client name, the AM's notes, retrieved **toolkit passages** and web-research text. It is *not* used to train models, but it does leave the network. Toolkits marked confidential and customer personal data must not be uploaded unless this is approved. | Information Security, Legal / Data Privacy |
| **Outbound firewall** | `api.anthropic.com:443` from the server (permanent). During install only: Docker Hub, `ghcr.io`, `pypi.org`, `registry.npmjs.org`, `huggingface.co` (model download, ~2 GB once). | Network team |
| **Inbound** | TCP 443 (and 80 for the redirect) from the intranet / VPN only. **Not from the internet.** | Network team |
| **DNS name** | An internal name, e.g. `am-pitch.telkomsel.internal`, pointing to the server. | Network / DNS team |
| **TLS certificate** | A certificate for that name from the company CA (preferred), or accept Caddy's own CA for a trial. | PKI / Security team |
| **Claude API account** | An Anthropic organisation and API key for Telkomsel, with a monthly spend limit set in the Anthropic console. | Procurement / IT |

> If Security does not allow a direct external API, the code is ready for a different LLM gateway
> (`backend/app/services/llm/`), e.g. Claude through a cloud provider in-region. That is a small, separate change,
> not part of this release.

## 1. Server

Pilot (10–50 AMs): **one Linux VM, 8 vCPU, 16 GB RAM (32 GB comfortable), 100 GB SSD**, Ubuntu 22.04/24.04 or RHEL 9.

- No GPU needed (embeddings run on CPU).
- Disk: database + uploaded toolkits + rendered slide images + the 2 GB embedding model + backups.
- Install Docker Engine with the Compose plugin (v2.24 or newer): `docker compose version`.
- `git` and `make`.
- The server's clock must be correct (NTP), because sessions and scheduling depend on it.

**Corporate proxy.**
- If the server reaches the internet only through a proxy, set `HTTPS_PROXY=http://proxy.host:port` in `.env`
  and configure Docker's own proxy for image pulls (the Docker docs: "Configure the daemon to use a proxy").
- If that proxy inspects TLS (you see `certificate verify failed`), put the company root CA as a `.crt` file in
  `deploy/ca/`. Both images then trust it (see `deploy/ca/README.md`).

## 2. Get the code

```bash
sudo mkdir -p /opt/am-pitch-assistant && sudo chown $USER /opt/am-pitch-assistant
git clone <your internal mirror of the repository> /opt/am-pitch-assistant
cd /opt/am-pitch-assistant
```

## 3. Configure `.env` (secrets live only here, never in git)

```bash
cp .env.example .env
chmod 600 .env
openssl rand -hex 32     # → JWT_SECRET
openssl rand -hex 24     # → POSTGRES_PASSWORD
```

Edit `.env`:

| Setting | Production value |
|---|---|
| `ANTHROPIC_API_KEY` | the company key |
| `LLM_PROVIDER` | `anthropic` |
| `JWT_SECRET` | 64 hex characters from above. Changing it later signs everyone out. |
| `POSTGRES_PASSWORD` | random, from above. **Set it before the first start**: Postgres only reads it when it creates the database (see Troubleshooting). |
| `BOOTSTRAP_ADMIN_EMAIL` | the admin's real work e-mail |
| `BOOTSTRAP_ADMIN_PASSWORD` | a strong temporary password. The app refuses to start with `admin123`. |
| `APP_DOMAIN` | `am-pitch.telkomsel.internal` (the name users type) |
| `TLS` | `/certs/fullchain.pem /certs/privkey.pem` (company certificate), or `internal` for a trial |
| `EMBEDDINGS_PROVIDER` / `COMPOSE_PROFILES` | keep `tei` / `tei` (multilingual semantic search) |
| `HTTPS_PROXY` | only if the server needs a corporate proxy |
| `RADAR_*` | optional, keep the defaults to start |

What production mode adds automatically (`docker-compose.prod.yml`):
- secure cookies;
- API docs switched off;
- weak secrets refused at start-up;
- automatic restarts;
- rotated logs;
- no internal port exposed.

## 4. TLS certificate

**Company certificate (recommended).**
- Copy the certificate chain and the key to `deploy/certs/fullchain.pem` and `deploy/certs/privkey.pem`.
- Set `TLS=/certs/fullchain.pem /certs/privkey.pem`.
- Protect the key: `chmod 600 deploy/certs/privkey.pem`. These files are git-ignored.

**Trial without a company certificate (`TLS=internal`).**
- Caddy creates its own certificate authority, and browsers show a warning until its root is trusted.
- To remove the warning, export the root and let IT push it to laptops:
  `docker compose -f docker-compose.yml -f docker-compose.prod.yml cp proxy:/data/caddy/pki/authorities/local/root.crt ./caddy-root.crt`
- Do not ask AMs to click through certificate warnings: it trains a bad habit.

## 5. Start

```bash
make prod-up      # builds the images and starts everything; first run 10–20 min (image builds + model download)
make prod-ps      # all services "Up"; api "healthy"
curl -k https://am-pitch.telkomsel.internal/api/health     # {"status":"ok"}
```

On every start, the API applies database migrations and creates the bootstrap admin if it is missing.
Logs: `make prod-logs`.

> **Do not run `python -m app.cli seed` in production.** It adds demo users with known passwords and fictional
> toolkits and deals. Use `make prod-glossary` below for the starter glossary only.

## 6. Admin first-day setup (in the browser)

1. Open `https://<APP_DOMAIN>`, sign in with the bootstrap admin, then **Change password** (bottom left).
2. `make prod-glossary` on the server. This loads the starter Indonesian/English glossary; edit it under **Glossary**.
3. **Deck templates**: upload the official Telkomsel master PPTX template and make it active. Every deck is built on it.
4. **Sales toolkits**: upload the current product sales toolkits (PDF / PPTX / DOCX, max 50 MB each).
   - Check the suggested tags (product, industry, use case) and confirm them.
   - Set a "valid until" date where a toolkit expires.
   - Upload only toolkits cleared in step 0 (no customer personal data).
5. Test: **Ask the knowledge base** a question you know the answer to and check the cited page.
6. Test a full pitch for a real client: research → confirm problems → generate deck and script → download.
   Read it as a client would.
7. **Users**: create accounts.
   - Use `am` for Account Managers, `manager` for sales leads (they see all AMs on the dashboard), and `admin` sparingly.
   - Per person: Admin → Users → *New user*.
   - Or in bulk on the server:
     ```bash
     make prod-user EMAIL=budi.santoso@telkomsel.co.id NAME="Budi Santoso" ROLE=am PASSWORD='Temp-Xyz-2026'
     ```
   - Deactivate leavers in **Users** (their projects stay).

## 7. Onboarding Account Managers

Send each AM:
- the URL;
- their e-mail login;
- a temporary password, through a separate channel (not in the same e-mail as the URL).

Ask them to **change it at first sign-in** (bottom-left "Change password").

A 30-minute kick-off covers:
1. Start a pitch.
2. Check the sources of every problem statement.
3. Mark wrong ones "Not relevant", because that feedback improves later research.
4. Confirm, generate, and edit a slide.
5. Download.
6. After the meeting, record the win/loss and rate the output.

Remind AMs of the rules:
- Internal notes (competitor, "already served") never appear in client output, but the AM still reviews every deck before sending it.
- Figures and product claims come only from toolkits, with citations shown in the app.

Security behaviour users may notice:
- After 8 failed sign-ins in 15 minutes for one account or one IP address, sign-in is blocked for 15 minutes.
- Sessions last 12 hours.

## 8. Backups and restore

```bash
make prod-backup                       # → backups/db-<time>.dump + backups/storage-<time>.tar.gz, keeps 14 days
crontab -e                             # daily at 01:15:
15 1 * * * cd /opt/am-pitch-assistant && deploy/backup.sh >> backups/backup.log 2>&1
```

- Copy `backups/` to another machine or storage every day; a backup on the same disk is not a backup.
- **Test a restore before go-live**, then every quarter. The restore replaces all data and asks you to type `RESTORE`:
  ```bash
  deploy/restore.sh backups/db-<time>.dump backups/storage-<time>.tar.gz
  ```
- Keep `.env` and `deploy/certs/` in your secret vault as well. Without `JWT_SECRET` and the DB password, the backup still restores, but on a new server you must set new values.

## 9. Updates

```bash
cd /opt/am-pitch-assistant
make prod-backup
git pull
make prod-up          # rebuilds, migrates the database on start, restarts; about 1–3 minutes of downtime
```

Plan updates outside working hours and tell the AMs.

To roll back: check out the previous commit, run `make prod-up`, and if a migration changed data, restore the backup taken before the update.

## 10. Operations

| What | How |
|---|---|
| Is it up? | `make prod-ps`; monitor `https://<APP_DOMAIN>/api/health` from your monitoring tool. |
| Logs | `make prod-logs` (api, worker, proxy). Kept 5 × 20 MB per service. |
| Audit of AI calls | Admin → **Jobs & LLM log**: prompts/responses per project, PII-masked. |
| Usage and quality | **Dashboard** (managers) and **Prompt quality** (admin). |
| Claude API cost | Spend limit and alerts in the Anthropic console. A pitch is roughly a few research + generation calls. |
| Disk | `df -h` and `docker system df`; remove old images with `docker image prune` after updates. |
| Restart one part | `docker compose -f docker-compose.yml -f docker-compose.prod.yml restart worker` |

## 11. Go-live checklist

- [ ] Security / privacy approval for the Claude API data flow (step 0) — written.
- [ ] DNS name resolves on the intranet and VPN; port 443 is closed from the internet.
- [ ] Company TLS certificate installed; no browser warning.
- [ ] `.env`: real API key, random `JWT_SECRET` and `POSTGRES_PASSWORD`, strong admin password, `chmod 600`.
- [ ] Admin changed the bootstrap password; no demo accounts exist (`am@example.com` etc.).
- [ ] Master template active; current toolkits uploaded, tags confirmed, expiry dates set.
- [ ] One end-to-end pitch reviewed by a sales lead and judged "sendable".
- [ ] Daily backup in cron, copied off the server; one restore tested.
- [ ] Health check in monitoring; Anthropic spend limit set.
- [ ] AM accounts created; kick-off session held; owner for toolkit updates named.

## Troubleshooting

| Symptom | Cause and fix |
|---|---|
| api restarts; log says `password authentication failed for user "am"` | `POSTGRES_PASSWORD` changed after the database was created. Put the old value back. On a fresh install only (no data yet), you may delete the volume instead: `docker compose -f docker-compose.yml -f docker-compose.prod.yml down -v`. |
| api exits: "JWT_SECRET must be set …" or "BOOTSTRAP_ADMIN_PASSWORD must be changed …" | Set strong values in `.env` (step 3). |
| Build fails with `certificate verify failed` | TLS-inspecting corporate proxy: add the company root CA to `deploy/ca/` (step 1). |
| Research / generation fails, log shows connection errors | Outbound to `api.anthropic.com` blocked or the proxy is not set: check the firewall and `HTTPS_PROXY`. |
| `embeddings` keeps restarting at first start | It is downloading the model (~2 GB) from huggingface.co; allow the host or wait. |
| Browser warns about the certificate | `TLS=internal` and the Caddy root is not trusted yet (step 4). |
| Everyone was signed out | `JWT_SECRET` changed, or sessions reached 12 hours. |
| "Too many failed sign-in attempts" | Wait 15 minutes, or `docker compose … restart api` to clear the counter. |
