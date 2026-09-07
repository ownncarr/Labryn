#!/usr/bin/env bash
set -e

cd "$(dirname "$0")"

echo "Starting Labrynn Agent Harness Backend on http://localhost:8000..."
exec python3 -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
