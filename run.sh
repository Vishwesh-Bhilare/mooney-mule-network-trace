#!/usr/bin/env bash
# TRACE runner. Usage: ./run.sh [all|setup|data|eval|api|test|db-up|db-down|db-init|db-logs]   (default: all)
#   setup  create .venv and install dependencies
#   data   generate SYNTHETIC dataset (skipped if it already exists; FORCE=1 to regenerate)
#   eval   run the four experiments -> experiments/results.json
#   api    start the API + viewer at http://localhost:${PORT:-8000}
#   db-up  start local PostgreSQL (Docker, docker-compose.yml)
#   db-init create PostgreSQL tables (python -m backend.app.core.init_db)
#   db-down stop local PostgreSQL   db-logs tail its logs
#   all    setup + data + eval + api
set -euo pipefail
cd "$(dirname "$0")"

PY="${PYTHON:-python3}"
VENV=".venv"
DATA="datasets/processed/synthetic_v1"
PORT="${PORT:-8000}"

setup() {
  command -v "$PY" >/dev/null || { echo "python3 not found"; exit 1; }
  [ -d "$VENV" ] || "$PY" -m venv "$VENV"
  # shellcheck disable=SC1091
  source "$VENV/bin/activate"
  pip install -q --upgrade pip
  pip install -q -r backend/requirements.txt
  echo "[setup] dependencies installed"
}

activate() { [ -d "$VENV" ] || setup; source "$VENV/bin/activate"; }

data() {
  activate
  if [ -f "$DATA/transactions.csv" ] && [ "${FORCE:-0}" != "1" ]; then
    echo "[data] $DATA exists (FORCE=1 to regenerate)"
  else
    python -m intelligence.ingestion.generator
  fi
  echo "[data] NOTE: this dataset is SYNTHETIC, not real bank data"
}

evaluate() {
  activate
  [ -f "$DATA/transactions.csv" ] || data
  python -m intelligence.evaluation.run
  echo "[eval] results written to experiments/results.json"
}

compose() { docker compose "$@" 2>/dev/null || docker-compose "$@"; }

db_up() {
  compose up -d postgres
  echo "[db] PostgreSQL starting (port from .env/docker-compose.yml; volume: trace_pgdata)"
}

db_init() {
  activate
  python -m backend.app.core.init_db
}

api() {
  activate
  echo "[api] viewer: http://localhost:$PORT   docs: http://localhost:$PORT/docs"
  exec uvicorn backend.app.main:app --host 0.0.0.0 --port "$PORT" ${RELOAD:+--reload}
}

smoke() {
  activate
  [ -f "$DATA/transactions.csv" ] || data
  python - <<'EOF'
from fastapi.testclient import TestClient
from backend.app.main import app
c = TestClient(app)
did = c.post("/api/data/upload", files={"file": open("datasets/processed/synthetic_v1/transactions.csv", "rb")}).json()["dataset_id"]
aid = c.post("/api/analysis/run", json={"dataset_id": did}).json()["analysis_id"]
nets = c.get("/api/networks", params={"analysis_id": aid}).json()
assert nets, "no networks detected"
print(f"[test] OK: {len(nets)} networks detected")
EOF
}

case "${1:-all}" in
  setup) setup ;;
  data) data ;;
  eval) evaluate ;;
  api) api ;;
  test) smoke ;;
  db-up) db_up ;;
  db-down) compose down ;;
  db-logs) compose logs -f postgres ;;
  db-init) db_init ;;
  all) setup; data; evaluate; api ;;
  *) echo "usage: $0 [all|setup|data|eval|api|test|db-up|db-down|db-init|db-logs]"; exit 1 ;;
esac
