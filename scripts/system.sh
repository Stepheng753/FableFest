#!/usr/bin/env bash
# FableFest: run, stop, inspect and test the app. Works from any directory.
set -euo pipefail

ROOT="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")/.." && pwd)"
CRED="$ROOT/config/credentials"
VENV="$ROOT/backend/.venv"
COMPOSE=(docker compose -f "$ROOT/infra/compose.yml")

usage() {
  cat <<EOF
Usage: system.sh <flag>

  --start     Build and start the Docker containers, wait until they are healthy
  --stop      Stop and remove the containers
  --restart   Stop, then start
  --status    Show container status
  --dev       Run uvicorn (reload) and Vite locally in the foreground; Ctrl-C stops both
  --test      Frontend tests and build, then backend pytest
  --help      Show this help

--start, --restart and --dev need config/credentials/{access,llm}.json and backend/data/projects/.
They create config/credentials/session.json if it is missing.
EOF
}

die() { echo "error: $*" >&2; exit 1; }
need() { command -v "$1" >/dev/null || die "$1 not found"; }

# json_value <file> <key> [default]
json_value() {
  python3 -I -c 'import json,sys; print(json.load(open(sys.argv[1])).get(sys.argv[2]) or sys.argv[3])' "$1" "$2" "${3:-}"
}

require_key() {
  local file="$CRED/$1" key="$2" value
  [[ -f "$file" ]] || die "missing config/credentials/$1 (copy config/examples/${1%.json}.example.json and fill it in)"
  value="$(json_value "$file" "$key" 2>/dev/null)" || die "config/credentials/$1 is not valid JSON"
  [[ -n "$value" && "$value" != YOUR_* ]] || die "config/credentials/$1 has no real \"$key\""
}

# The cookie-signing key is made here, on the host, so the containers can mount config/ read-only.
# A key left by an older version (backend/data/.auth_secret) is carried over, so nobody is signed out.
ensure_session() {
  [[ -f "$CRED/session.json" ]] && return
  python3 -I - "$CRED/session.json" "$ROOT/backend/data/.auth_secret" <<'PY'
import json, os, secrets, sys
target, legacy = sys.argv[1:]
try:
    key = open(legacy).read().strip()
    if len(bytes.fromhex(key)) < 16:
        raise ValueError
except (OSError, ValueError):
    key = secrets.token_hex(32)
fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
with os.fdopen(fd, "w") as f:
    f.write(json.dumps({"secret": key}) + "\n")
PY
  echo "created config/credentials/session.json"
}

# Fail before touching running containers, so a half-configured update leaves the old ones up.
preflight() {
  need python3
  require_key access.json password
  require_key llm.json api_key
  [[ -d "$ROOT/backend/data/projects" ]] || die "missing backend/data/projects/ (first install: mkdir -p backend/data/projects)"
  ensure_session
}

do_start() { need docker; preflight; "${COMPOSE[@]}" up -d --build --wait; }
do_stop() { need docker; "${COMPOSE[@]}" down; }

ensure_backend_deps() {
  need python3
  [[ -x "$VENV/bin/python" ]] || python3 -m venv "$VENV"
  "$VENV/bin/python" -c 'import fastapi, uvicorn, pytest, multipart, imageio_ffmpeg' 2>/dev/null \
    || "$VENV/bin/pip" install -q -r "$ROOT/backend/requirements.txt"
}

ensure_frontend_deps() {
  need npm
  [[ -x "$ROOT/frontend/node_modules/.bin/vite" && -x "$ROOT/frontend/node_modules/.bin/vitest" ]] \
    || (cd "$ROOT/frontend" && npm ci)
}

do_dev() {
  preflight
  ensure_backend_deps
  ensure_frontend_deps
  local bport fport
  bport="$(json_value "$ROOT/config/app.json" backend_port 8000)"
  fport="$(json_value "$ROOT/config/app.json" frontend_port 5173)"
  # only the two processes started here are ever signalled
  pids=()
  trap 'kill "${pids[@]}" 2>/dev/null || true; wait 2>/dev/null || true' EXIT
  trap 'exit 0' INT TERM
  (cd "$ROOT/backend" && exec "$VENV/bin/uvicorn" app.main:app --reload --reload-dir app --host 127.0.0.1 --port "$bport") &
  pids+=($!)
  (cd "$ROOT/frontend" && exec node_modules/.bin/vite --host 127.0.0.1 --port "$fport" --strictPort) &
  pids+=($!)
  echo "backend:  http://127.0.0.1:$bport/api/health"
  echo "frontend: http://127.0.0.1:$fport"
  wait -n || true
}

do_test() {
  ensure_frontend_deps
  (cd "$ROOT/frontend" && npm test && npm run build)
  ensure_backend_deps
  (cd "$ROOT/backend" && "$VENV/bin/python" -m pytest -q tests)
}

[[ $# -eq 1 ]] || { usage >&2; exit 1; }
case "$1" in
  --start) do_start ;;
  --stop) do_stop ;;
  --restart) need docker; preflight; do_stop; do_start ;;
  --status) need docker; "${COMPOSE[@]}" ps ;;
  --dev) do_dev ;;
  --test) do_test ;;
  --help|-h) usage ;;
  *) echo "error: unknown flag '$1'" >&2; usage >&2; exit 1 ;;
esac
