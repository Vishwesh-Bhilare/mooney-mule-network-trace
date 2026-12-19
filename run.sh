#!/usr/bin/env bash
# TRACE runner. Usage: ./run.sh [all|setup|data|eval|api|test|unit|masking-demo|db-init|neo4j-up|neo4j-load|neo4j-down]   (default: all)
#   setup  create .venv and install dependencies
#   data   generate SYNTHETIC dataset (skipped if it already exists; FORCE=1 to regenerate)
#   eval   run the four experiments -> experiments/results.json
#   api    start the API + viewer at http://localhost:${PORT:-8000}
#   unit   pytest tests/unit (hermetic unit tests; no DB/Neo4j/network needed)
#   masking-demo  run the masking line end to end on synthetic bank-style data (no DB needed)
#   db-init create Supabase PostgreSQL tables (python -m backend.app.core.init_db)
#   neo4j-up   start local Neo4j (docker compose; Browser http://localhost:7474)
#   neo4j-load load the synthetic dataset + analysis into Neo4j (extra args pass through)
#   neo4j-down stop local Neo4j (data volume kept)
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

db_init() {
  activate
  python -m backend.app.core.init_db
}

neo4j_up() {
  docker compose up -d
  echo "[neo4j] Browser: http://localhost:7474  Bolt: bolt://localhost:7687 (creds: NEO4J_USER/NEO4J_PASSWORD in .env)"
}

neo4j_down() {
  docker compose down
}

neo4j_load() {
  activate
  python -m backend.app.core.load_neo4j "$@"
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

masking_demo() {
  activate
  python -m masking_line demo "$@"
}

case "${1:-all}" in
  setup) setup ;;
  data) data ;;
  eval) evaluate ;;
  api) api ;;
  test) smoke ;;
  unit) activate; python -m pytest tests/unit -q ;;
  masking-demo) shift; masking_demo "$@" ;;
  db-init) db_init ;;
  neo4j-up) neo4j_up ;;
  neo4j-down) neo4j_down ;;
  neo4j-load) shift; neo4j_load "$@" ;;
  all) setup; data; evaluate; api ;;
  *) echo "usage: $0 [all|setup|data|eval|api|test|unit|masking-demo|db-init|neo4j-up|neo4j-load|neo4j-down]"; exit 1 ;;
esac
