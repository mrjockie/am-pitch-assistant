#!/usr/bin/env bash
# First start of a codespace: write a demo .env, build and start the stack, add demo data.
set -euo pipefail
cd "$(dirname "$0")/.."

if [ ! -f .env ]; then
  cp .env.example .env
  sed -i "s/^JWT_SECRET=.*/JWT_SECRET=$(openssl rand -hex 32)/" .env
  # Keyword search instead of the 2 GB embedding model: faster start, fine for a demo.
  sed -i "s/^EMBEDDINGS_PROVIDER=.*/EMBEDDINGS_PROVIDER=hash/; /^COMPOSE_PROFILES=/d" .env
  if [ -n "${ANTHROPIC_API_KEY:-}" ]; then
    echo "ANTHROPIC_API_KEY secret found: real Claude answers (the key is read from the environment, not written to .env)."
    sed -i "s/^LLM_PROVIDER=.*/LLM_PROVIDER=anthropic/" .env
  else
    echo "No ANTHROPIC_API_KEY secret: offline demo mode with sample answers."
    sed -i "s/^LLM_PROVIDER=.*/LLM_PROVIDER=fake/" .env
  fi
fi

# Docker-in-Docker may need a few seconds after the container starts.
for _ in $(seq 1 30); do docker info >/dev/null 2>&1 && break; sleep 2; done

docker compose up -d --build
docker compose exec -T api python -m app.cli seed

cat <<'MSG'

=====================================================================
 AM Pitch Assistant is running. Open the "Ports" tab → port 3000.
   Account Manager : am@example.com       / am123456
   Manager         : manager@example.com  / manager123
   Admin           : admin@example.com    / admin123
 Demo data only. Do not upload real toolkits or client information.
=====================================================================
MSG
