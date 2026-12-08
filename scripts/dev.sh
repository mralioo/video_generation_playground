#!/usr/bin/env bash
# Run every service locally without Docker (needs .venv with services' requirements + studio_core,
# ffmpeg, node 22+, `npm install --install-links` in services/motion and services/agents,
# Playwright Chromium, and a Postgres reachable at $DATABASE_URL — `make db` starts one).
# Ctrl-C stops everything.
set -euo pipefail
cd "$(dirname "$0")/.."
[ -f .env ] && set -a && . ./.env && set +a

export STUDIO_DATA_DIR="${STUDIO_DATA_DIR:-$PWD/studio_data}"
export DATABASE_URL="${DATABASE_URL:-postgresql://studio:studio@localhost:55432/studio}"
export CONTEXT_DIR="${CONTEXT_DIR:-$PWD/context}" INTAKE_DIR="${INTAKE_DIR:-$PWD/intake}"
export CONTRACTS_DIR="$PWD/contracts/schema" INTERNAL_TOKEN="${INTERNAL_TOKEN:-dev}"
API_PORT="${STUDIO_API_PORT:-8010}"
export MEDIA_URL=http://127.0.0.1:8101 GENERATION_URL=http://127.0.0.1:8102 VOICE_URL=http://127.0.0.1:8103 \
       MOTION_URL=http://127.0.0.1:8104 AGENTS_URL=http://127.0.0.1:8105 STUDIO_INTERNAL_URL=http://127.0.0.1:$API_PORT
UV="$PWD/.venv/bin/uvicorn"
pids=()
trap 'kill "${pids[@]}" 2>/dev/null' EXIT INT TERM
(cd services/media      && exec "$UV" app.main:app --port 8101) & pids+=($!)
(cd services/generation && exec "$UV" app.main:app --port 8102) & pids+=($!)
(cd services/voice      && exec "$UV" app.main:app --port 8103) & pids+=($!)
(cd services/motion     && PORT=8104 exec node src/server.mjs) & pids+=($!)
(cd services/agents     && PORT=8105 OPENWORKER_STATE_DIR="$STUDIO_DATA_DIR/.openworker" exec node src/server.mjs) & pids+=($!)
(cd services/studio-api && exec "$UV" app.main:app --port "$API_PORT" --reload) & pids+=($!)
echo "Montage Studio (dev) → http://localhost:$API_PORT/"
wait
