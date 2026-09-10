#!/usr/bin/env bash
set -e

cd "$(dirname "$0")"

# Loopback by default, matching app/config.py. This script used to hardcode
# --host 0.0.0.0, which silently overrode that default and published an
# unauthenticated API — and the gRPC code-execution service — to every machine
# on the network. Override deliberately if you mean to:  HOST=0.0.0.0 ./run.sh
HOST="${HOST:-127.0.0.1}"
PORT="${PORT:-8000}"

# The venv, not whatever `python3` resolves to — the interpreter on PATH is a
# bare 3.15 with none of the dependencies installed.
PY="./.venv/Scripts/python.exe"
[ -x "$PY" ] || PY="./.venv/bin/python"
[ -x "$PY" ] || PY="python3"

echo "Starting Labrynn Agent Harness Backend on http://${HOST}:${PORT} ..."
exec "$PY" -m uvicorn app.main:app --host "$HOST" --port "$PORT" --reload
