#!/usr/bin/env bash
# FableFest process manager: start/stop/restart backend + frontend in the background.
set -euo pipefail

ROOT="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")/.." && pwd)"
RUN="$ROOT/tmp/run"
CONFIG="$ROOT/config/app.json"

usage() {
  cat <<EOF
Usage: system.sh <flag>

  --start     Start backend (FastAPI) and frontend (Vite) in the background
  --stop      Stop both cleanly
  --restart   Stop, then start
  --help      Show this help

PIDs and logs live in tmp/run/ (backend.pid, frontend.pid, backend.log, frontend.log).
Requires config/app.json (copy from config/credential_examples/app.example.json).
EOF
}

die() { echo "error: $*" >&2; exit 1; }

cfg() { python3 -I -c "import json,sys;print(json.load(open('$CONFIG')).get('$1','$2'))"; }

is_running() { [[ -f "$1" ]] && kill -0 "$(cat "$1")" 2>/dev/null; }

stop_one() {
  local name="$1" pidf="$RUN/$1.pid"
  if is_running "$pidf"; then
    local pid; pid="$(cat "$pidf")"
    # kill the whole process group so child workers exit too
    kill -- -"$(ps -o pgid= "$pid" | tr -d ' ')" 2>/dev/null || kill "$pid" 2>/dev/null || true
    for _ in $(seq 1 20); do kill -0 "$pid" 2>/dev/null || break; sleep 0.25; done
    kill -0 "$pid" 2>/dev/null && kill -9 "$pid" 2>/dev/null || true
    echo "stopped $name"
  else
    echo "$name not running"
  fi
  rm -f "$pidf"
}

start_one() {
  local name="$1" dir="$2"; shift 2
  local pidf="$RUN/$name.pid"
  if is_running "$pidf"; then echo "$name already running (pid $(cat "$pidf"))"; return; fi
  rm -f "$pidf"
  # New session via setsid; the inner shell writes its own PID then exec()s the command, so the
  # pidfile holds the real process (and its process group id), which --stop can kill reliably.
  ( cd "$dir" && setsid bash -c 'echo $$ >"$1"; shift; exec "$@"' _ "$pidf" "$@" >"$RUN/$name.log" 2>&1 </dev/null & )
  for _ in $(seq 1 20); do [[ -s "$pidf" ]] && break; sleep 0.1; done
  [[ -s "$pidf" ]] || die "$name failed to start; see tmp/run/$name.log"
  echo "started $name (pid $(cat "$pidf")), log: tmp/run/$name.log"
}

do_start() {
  [[ -f "$CONFIG" ]] || die "missing $CONFIG (copy config/credential_examples/app.example.json to config/app.json)"
  [[ -f "$ROOT/config/comfyui.json" ]] || echo "warn: config/comfyui.json missing; comfy_cloud provider disabled (mock only)"
  command -v python3 >/dev/null || die "python3 not found"
  command -v npm >/dev/null || die "npm not found"
  mkdir -p "$RUN"
  local bport fport; bport="$(cfg backend_port 8000)"; fport="$(cfg frontend_port 5173)"
  if [[ ! -d "$ROOT/backend/.venv" ]]; then
    echo "creating backend venv..."
    python3 -m venv "$ROOT/backend/.venv"
    "$ROOT/backend/.venv/bin/pip" install -q -r "$ROOT/backend/requirements.txt"
  fi
  [[ -d "$ROOT/frontend/node_modules" ]] || { echo "installing frontend deps..."; (cd "$ROOT/frontend" && npm install --silent); }
  start_one backend "$ROOT/backend" "$ROOT/backend/.venv/bin/uvicorn" app.main:app --host 127.0.0.1 --port "$bport"
  BACKEND_PORT="$bport" start_one frontend "$ROOT/frontend" npm run dev -- --host 127.0.0.1 --port "$fport" --strictPort
  echo "backend:  http://127.0.0.1:$bport"
  echo "frontend: http://127.0.0.1:$fport"
}

do_stop() { mkdir -p "$RUN"; stop_one frontend; stop_one backend; }

[[ $# -eq 1 ]] || { usage >&2; exit 1; }
case "$1" in
  --start) do_start ;;
  --stop) do_stop ;;
  --restart) do_stop; do_start ;;
  --help|-h) usage ;;
  *) echo "error: unknown flag '$1'" >&2; usage >&2; exit 1 ;;
esac
