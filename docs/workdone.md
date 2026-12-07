# TRACE — Work Done

Status: **Milestone 1 complete** (end-to-end MVP pipeline working) + **PostgreSQL persistence complete** (Supabase hosted Postgres — record of truth; write + DB-backed reads after restart) + **Neo4j graph mirror complete** (local Docker; explicit load + background dual-write + Cypher API + viewer expand/trace) + **investigation cases + evidence reports complete**. Last updated: 2026-12-06.

The full story is in `context.md`; the system design is in `architecture.md`; what remains is in `whattodo.md`.

---

## 1. Project foundation

- [x] Project direction finalised: hybrid Graph Analytics + Machine Learning + Behavioural Analysis.
- [x] Detection scope finalised: whole suspicious networks, not single accounts.
- [x] Product framing: analyst-support B2B enterprise platform (never freezes accounts or declares criminality).
- [x] Repository structure (`backend/`, `intelligence/`, `frontend/`, `datasets/`, `experiments/`, `docs/`).
- [x] `context.md` handoff document and `README.md` with run instructions, results and limitations.
- [x] `run.sh` runner: `all | setup | data | eval | api | test | db-init | neo4j-up | neo4j-load | neo4j-down`.
- [x] Python virtual environment (`.venv`, Python 3.13) with backend dependencies installed.

## 2. Data layer

- [x] Canonical transaction schema defined (required: `transaction_id`, `source_account`, `destination_account`, `amount`, `timestamp`; optional: `transaction_type`, `channel`, `label`).
- [x] CSV validation and normalisation with rejection counts — `intelligence/ingestion/loader.py` (duplicate IDs, self-transfers, bad amounts/timestamps rejected).
- [x] Synthetic data generator with planted rings and hard negatives — `intelligence/ingestion/generator.py`:
  - 2,000 accounts, ~40,600 transactions
  - 57 planted mule accounts in 6 rings (4 layering chains, 2 cycles)
  - marketplace hubs and payroll bursts as legitimate hard negatives
  - mules also carry camouflage activity
  - ground truth written to a separate file (`ground_truth.json`) so the pipeline never sees labels
- [x] AMLSim ingestion adapter and processed AMLSim dataset (`intelligence/ingestion/amlsim_adapter.py` → `datasets/processed/amlsim_v1/`) plus a diagnostic script (`intelligence/evaluation/diagnose_amlsim.py`).
- [x] Processed datasets: `datasets/processed/synthetic_v1/`, `datasets/processed/amlsim_v1/`; raw CSVs in `datasets/raw/`.

## 3. Intelligence engines

- [x] Directed account graph construction (`networkx.DiGraph`, aggregated per account pair) — `intelligence/graph/signals.py`.
- [x] Graph intelligence: Louvain community detection, sampled betweenness centrality (k=300), degree centrality, temporal-cycle membership.
- [x] Time-respecting chain and cycle detection by edge DP (6h window, ≥2,000 minimum transfer, 0.4x–1.02x amount ratio, depth ≤ 6, back-and-forth ignored) — `intelligence/temporal/chains.py`.
- [x] Bounded timestamp-aware path search for investigation (≤6 hops) — `intelligence/temporal/paths.py`.
- [x] Behavioural features: velocity, amount stats, unique counterparties, in/out ratio, burst patterns, degree (log-scaled; account age deliberately excluded).
- [x] Temporal pass-through features (≥80% of an incoming amount re-sent within 12h).
- [x] Isolation Forest anomaly scoring.
- [x] TAMR fusion `R(i) = 0.30·Sg + 0.25·Sb + 0.25·St + 0.20·Sf` with per-component weighted contributions.
- [x] Evidence-linked network grouping (chain-evidence edges only; top 8% self-risk to stay; ≥3 members; ≥1 member in top 3%).
- [x] Network risk `R(C) = 0.4·Mean + 0.4·P90 + 0.2·Coordination` (coordination = share of outgoing volume staying inside the network).
- [x] Per-account plain-language explanations with chain/cycle evidence transaction IDs.
- [x] End-to-end orchestration — `intelligence/pipeline.py`.

## 4. Backend API + viewer

- [x] FastAPI app (`backend/app/main.py`) with Supabase PostgreSQL persistence + in-memory cache (fallback only if Supabase is unreachable; see §6):
  - `POST /api/data/upload`
  - `POST /api/analysis/run`
  - `GET /api/health` (PostgreSQL status: `postgresql` or `unavailable (in-memory fallback)`)
  - `GET /api/analysis/status/{id}`
  - `GET /api/networks`, `GET /api/networks/{id}` (accounts, edges, transaction IDs, caveat)
  - `GET /api/accounts/{id}`, `GET /api/accounts/{id}/neighbors`
  - `GET /api/paths` (observed sequences, explicitly not fund attribution)
  - `GET /api/alerts`
  - `GET /api/graph/*` (Neo4j-backed; see §8)
  - `POST/GET/PATCH /api/cases[/{id}]`, `GET /api/cases/{id}/report` (see §9)
  - `GET /` → viewer
- [x] Minimal Cytoscape network viewer (`frontend/viewer.html`): upload CSV → Analyse → click a network; click an account to expand neighbours or trace a path (Neo4j); open a case + report from a network.
- [x] Smoke test (`./run.sh test`): upload → analyse → assert networks detected. Latest run: **6 networks detected**.

## 5. Evaluation

- [x] Evaluation harness with four experiments + two ablations — `intelligence/evaluation/run.py`.
- [x] Fixed alert budget chosen in advance (top 3% of accounts, not derived from labels).
- [x] Account-level metrics: PR-AUC, precision, recall, F1, FPR.
- [x] Network-level metrics: ring recall (≥50% of a ring inside one network), best-match Jaccard, network purity.
- [x] Pipeline latency measured.
- [x] Results written to `experiments/results.json` (and `experiments/results_amlsim.json`).

### Latest results (SYNTHETIC data, single seed, top-3% alert budget)

| Method | PR-AUC | Precision | Recall | F1 | FPR |
|---|---|---|---|---|---|
| E1 rule-based baseline | 0.085 | 0.233 | 0.246 | 0.239 | 0.0237 |
| E2 behavioural ML (Isolation Forest, Sb) | 0.169 | 0.000 | 0.000 | 0.000 | 0.0309 |
| E3 graph intelligence (Sg) | 0.859 | 0.800 | 0.842 | 0.821 | 0.0062 |
| **E4 TRACE hybrid (TAMR)** | **0.972** | **0.933** | **0.982** | **0.957** | 0.0021 |
| ablation: temporal pass-through only (St) | 0.830 | 0.767 | 0.807 | 0.786 | 0.0072 |
| ablation: chain only (Sf) | 0.731 | 0.733 | 0.772 | 0.752 | 0.0082 |

Network level: ring recall = 1.00, mean best Jaccard = 0.75, networks detected = 6, mean purity = 0.75.

> These figures are optimistic: synthetic data, one seed, and chain parameters were tuned after viewing results on the same dataset. Always regenerate from `experiments/results.json` rather than quoting this file.

## 6. PostgreSQL persistence (Supabase hosted — only database)

Decision: **Supabase hosted PostgreSQL** via Session-pooler `DATABASE_URL`. There is no on-machine database (the earlier setup was removed completely — no service, volume, or fallback config). Supabase API keys live only in the git-ignored local `.env`. The Neo4j mirror followed in §7-§8.

- [x] Hosted infrastructure — Supabase managed Postgres reached via its pooler `DATABASE_URL` in `.env`; tables created with `./run.sh db-init`. No local database process/service is run.
- [x] Config — `.env.example` committed (`.env` git-ignored, `!.env.example` exception in `.gitignore`) with Supabase placeholders only; real `DATABASE_URL` (pooler URI) and API keys exist solely in the local `.env`. `postgres://`/`postgresql://` URLs are normalised to psycopg v3 in code.
- [x] Dependencies — `sqlalchemy`, `psycopg[binary]`, `python-dotenv` added to `backend/requirements.txt`.
- [x] Connection layer — `backend/app/core/database.py`: engine (`pool_pre_ping`), `SessionLocal`, declarative `Base`, `get_db`, `init_db()` (`create_all`), `db_status()` (`SELECT 1`, never raises); repo-root `.env` loaded when available.
- [x] Schema — `backend/app/models/tables.py` (10 tables): `datasets`, `accounts` (composite PK `dataset_id + account_id`), `transactions` (composite FKs to accounts, unique per dataset+`transaction_id`, indexes on accounts/timestamp), `analyses`, `account_features` (behaviour features + TAMR `Sg/Sb/St/Sf/c_* /R` + community + `ev_depth` + `factors` JSONB), `network_alerts`, `network_members`, `evidence` (chain/cycle `tx_ids` JSONB), `investigations` (table ready ahead of cases endpoints), `audit_logs`.
- [x] Write path — `backend/app/services/persistence.py::save_dataset/save_analysis`: bulk inserts directly to Supabase (accounts before transactions for FK integrity), features/networks/members/evidence/audit rows; idempotent per id. Wired into upload/analysis in `main.py` as best-effort writes (failures logged, never fatal; in-memory cache then serves the session).
- [x] Read path — `load_dataset`/`load_analysis` rebuild the pipeline result (transactions DataFrame, scores DataFrame, networks, evidence maps, factors, graph) from PostgreSQL on an in-memory cache miss, so `dataset_id`/`analysis_id` keep working after an API restart. In-memory storage remains only as fallback when PostgreSQL is unreachable.
- [x] Table creation at startup (`main.py` startup hook + lazy ensure in `_persist`, so TestClient without lifespan also works); `GET /api/health` reports DB status without leaking credentials.
- [x] Runner command — `./run.sh db-init` (`python -m backend.app.core.init_db`, prints the 10 tables).
- [x] Manual inspection documented — Supabase Dashboard Table Editor (`public` schema), psql over the pooler `DATABASE_URL` from `.env` (`\dt`, `\d <table>` for schema, SQL counts/queries for results), or a GUI client using the Supabase connection details; see `README.md` §Database. There is no in-app DB browser page yet.
- [x] Verified:
  - `./run.sh db-init` → `PostgreSQL tables ready (10): ...`
  - `./run.sh test` → `[test] OK: 6 networks detected`; per run persisted **40,637 transactions, 2,000 accounts, 2,000 account_features, 6 network_alerts, 102 evidence rows (91 chain + 11 cycle)** (counts accumulate across runs in a dev DB).
  - DB-down fallback: with `DATABASE_URL` pointing at a dead port, `/api/health` reports `unavailable (in-memory fallback)` and upload still returns 200 from cache.
  - Restart survival: clearing `DATASETS`/`ANALYSES` in-process and querying the old `analysis_id` from PostgreSQL returned status, 6 networks, network detail, top alert (`ACC01935`, R=93.9), account card, neighbors and paths; re-running analysis on the old `dataset_id` also worked and persisted a new analysis.
  - Supabase switch (2026-12-06): with real pooler `DATABASE_URL` in local `.env` only, `./run.sh db-init` created the 10 tables in Supabase and `./run.sh test` wrote directly to Supabase (verified counts: 1 dataset, 40,637 transactions, 2,000 account_features, 6 network_alerts NET001–NET006, 102 evidence). Cloud bulk inserts take ~2–3 min for 40k rows via the pooler.
- [x] **Local database removed completely (2026-12-06):** Docker database service/compose file, container, network and volume deleted; local fallback lines stripped from `.env` (verified 0 localhost / `POSTGRES_*` lines; `.env` now contains only Supabase settings) and from `.env.example`/code/`run.sh` (only `./run.sh db-init` remains) and docs; code default is a Supabase template URL. Verified with the local container gone: `GET /api/health` → `{"status": "ok", "database": "postgresql"}` against Supabase, proving records are written directly to Supabase with nothing running on-machine.

Explicitly not part of this step: Neo4j load (done next, §7), Alembic migrations (schema is created with `create_all` for now), cases/report endpoints (table exists, endpoints do not), in-app database browser page.

---

## 7. Neo4j graph mirror (local Docker — implemented 2026-12-06)

Decision: **local Docker service for Neo4j only** (`neo4j:5`, container `trace-neo4j`, named volumes `neo4j_data`/`neo4j_logs`); Supabase PostgreSQL stays the record of truth and NetworkX still runs the batch pipeline. Credentials (`NEO4J_USER`/`NEO4J_PASSWORD`/`NEO4J_URI=bolt://localhost:7687`) live only in the git-ignored `.env`; `.env.example` carries placeholders.

- [x] **Infra** — `docker-compose.yml` (Browser :7474, Bolt :7687, `cypher-shell` healthcheck, 512m/1G heap) + `./run.sh neo4j-up|neo4j-load|neo4j-down`. Verified: container healthy, server 5.26.34, Browser HTTP 200.
- [x] **Connection layer** — `backend/app/core/graph_database.py`: driver from `.env`, `neo4j_status()` never raises; `GET /api/health` now reports `neo4j: available|unavailable` alongside the PostgreSQL status. Official `neo4j` driver added to `backend/requirements.txt`.
- [x] **Loader** — `backend/app/services/graph_persistence.py::load_graph` + CLI `backend/app/core/load_neo4j.py` (`./run.sh neo4j-load`):
  - Schema (dataset-scoped, uniqueness on `(dataset_id, account_id)` / `(dataset_id, analysis_id, network_id)`): `(:Account {dataset_id, account_id, account_type, created_at, first_seen, last_seen, risk, sg, sb, st, sf, community, community_size, ev_depth, in_temporal_cycle})`, `[:TRANSFER {dataset_id, transaction_id, amount, timestamp, t, transaction_type, channel}]` (one relationship **per transaction**, `t` = epoch seconds for temporal range queries), `(:Account)-[:IN_NETWORK {risk}]->(:Network {...risk, mean_risk, p90_risk, coordination, internal_volume})`; indexes on `Account.risk` and `TRANSFER.t`.
  - Replace-per-dataset (delete that dataset's nodes, then batched `UNWIND` writes in chunks of 2,000) ⇒ idempotent reloads. Sources: `--csv` (default synthetic_v1, runs the pipeline locally unless `--no-analyse`; sibling `accounts.csv` supplies `account_type`/`created_at`) or `--dataset-id` from Supabase (+ latest/given `--analysis-id` via `persistence.load_analysis`).
- [x] **Verified**:
  - `./run.sh neo4j-load` → `2000 accounts, 40637 transfers, 6 networks, 78 network members` (~8s), identical on re-run (idempotent).
  - Cypher checks: constraints present; top-risk account `ACC01935` R=93.9 (matches the PostgreSQL-verified value); networks NET001–NET006 with risks 86.3…68.1; 11 accounts `in_temporal_cycle=true`; bounded cycle-pattern query `[:TRANSFER*3..6]` returns cycles; 2-hop neighbourhood of the top account = 1,447 accounts.
  - `GET /api/health` → `{"status": "ok", "database": "postgresql", "neo4j": "available"}`.

Explicitly not part of this step: API endpoints serving graph queries from Neo4j (paths/neighbours still NetworkX/PostgreSQL), automatic dual-write of API analyses to Neo4j (load is an explicit CLI step), Neo4j Aura deployment, evidence nodes.

---

## 8. Neo4j graph queries + dual-write (implemented 2026-12-06)

- [x] **Cypher-backed API** — `backend/app/api/graph.py` (router `/api/graph`, dataset-scoped, 15-30 s query timeouts → 504 instead of hanging): `GET /datasets`, `/alerts`, `/networks`, `/networks/{id}`, `/accounts/{acct}/neighbors`, `/accounts/{acct}/expand` (1-3 hops), `/paths` (time-ordered, gap-bounded, simple paths, max 5 hops), `/cycles` (time-ordered cycles among `in_temporal_cycle` accounts).
- [x] **Dual-write** — `POST /api/analysis/run` queues `main.py::_mirror_graph` as a FastAPI background task (`load_graph`, replace-per-dataset, ~8 s). Failures are logged, never fatal; response now includes `dataset_id` and `graph_mirror: queued`.
- [x] **Viewer** — `frontend/viewer.html`: click an account → *Expand neighbours* (top 15 in/out by amount) and *Trace path from here* (click a second node; shortest time-ordered path highlighted red with transaction IDs).
- [x] **Verified** — all endpoints return data matching PostgreSQL (top alert `ACC01935` R=93.9, NET001-NET006); a UI upload appeared in `/api/graph/networks` within ~15 s; expand and trace path exercised in the viewer.

Known limits: Neo4j keeps only the latest analysis per dataset; each upload creates a new dataset in Neo4j (no pruning); `/cycles` is deduplicated per account set (see §10); expand/trace can pull in accounts outside the network.

---

## 9. Investigation cases + reports (implemented 2026-12-06)

- [x] **Cases API** — `backend/app/api/cases.py`, `services/cases.py`, `schemas/cases.py`: `POST /api/cases` (analysis_id + network_id), `GET /api/cases`, `GET/PATCH /api/cases/{id}` (status open/in_review/escalated/closed, notes, title). Uses the existing `investigations` table; create/update/report are written to `audit_logs`.
- [x] **Report** — `GET /api/cases/{id}/report[?format=md]`: built only from stored PostgreSQL evidence (network metrics, member accounts with Sg/Sb/St/Sf and factors, internal transfers, chain/cycle transaction ids, evidence timeline, analyst notes, caveats). Restart-safe; no LLM.
- [x] **Viewer** — network details have *Open case + report*.

Known limits: cases link to a network only (no account-level cases); no auth/actor identity beyond `created_by`; report timeline capped at 500 transfers.

---

## 10. Frontend-ready API (2026-12-06)

- [x] `GET /api/analyses` (list persisted analyses) and `GET /api/overview?analysis_id=` (transactions, volume, accounts, networks, high-priority / review counts at R>=70 / R>=50, risk histogram, daily activity, top networks and accounts). Computed in SQL from PostgreSQL, so no analysis restore or graph rebuild (`backend/app/api/overview.py`).
- [x] CORS enabled for the Next.js dev origin (`CORS_ORIGINS`, default `http://localhost:3000,http://127.0.0.1:3000`).
- [x] `/api/graph/cycles` deduplicated per account set (fastest traversal kept, `instances` = traversals found).

---

## 11. Next.js frontend scaffold (2026-12-06)

- [x] `frontend/` is now a Next.js app (App Router, TypeScript, plain CSS variables in the navy / cyan / amber / red palette, Cytoscape.js, Recharts). `frontend/viewer.html` is kept and still served by the API at `/`.
- [x] **Intelligence Overview** (`/`): transactions, accounts, networks, high-priority (R>=70) and review (R>=50) counts, total volume, risk histogram, transactions per day, top networks and top accounts, all from `GET /api/overview`.
- [x] **Network Explorer** (`/explorer`): network list, Cytoscape graph with risk colours and transfer edges, account details (factors, components, chain evidence), *Expand neighbours* via `/api/graph/accounts/{id}/neighbors` (dashed nodes are outside the network), *Open case + report*.
- [x] Analysis picker in the header (from `GET /api/analyses`, remembered in localStorage). Dev server on :3000 (`cd frontend && npm install && npm run dev`); API base URL via `NEXT_PUBLIC_API_URL` (default `http://localhost:8000`).

Also in the Explorer: *Trace path from here* (click a second account; shortest time-ordered path from `/api/graph/paths` highlighted red, hops and transaction ids listed) and a *Colour by risk / community* toggle. Not built yet in the Explorer: time filters (needs per-edge timestamps from `/api/networks/{id}`). Not built yet at all: Account Intelligence, Investigation Workspace, Model Evaluation screens.

---

## Model Evaluation screen (2026-12-07)

- [x] `GET /api/evaluation` (lists `experiments/results*.json`) and `GET /api/evaluation/{name}` (computed results + caveats) in `backend/app/api/evaluation.py`. Read-only: only `results*.json` inside `experiments/` can be requested, NaN/inf are served as null, and numbers are never recomputed or edited.
- [x] `/evaluation` page: algorithm comparison (PR-AUC, precision, recall, F1, false-positive rate at the fixed alert budget, best per column highlighted), network-level metrics (ring recall, mean best Jaccard, networks detected, purity), per-ring coverage and the "read before quoting" caveats (dataset-specific for synthetic vs AMLSim).
- [x] Tests: `tests/api/test_evaluation.py`.

Not built: re-running the evaluation from the UI (use `./run.sh eval`) and confidence intervals (needs multi-seed evaluation).

---

## What is explicitly NOT done yet

See `whattodo.md`. Highlights: finishing the `main.py` split (api/schemas), Alembic migrations, Next.js UI, network evolution, behaviour fingerprinting, LLM investigation assistant, automated test suite/CI, multi-seed evaluation, XGBoost/GNN experiments.
