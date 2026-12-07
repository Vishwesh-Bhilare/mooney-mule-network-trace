# TRACE — What To Do

Prioritised backlog from the milestone-1 + PostgreSQL + Neo4j + cases state. Done work is in `workdone.md`; the design is in `architecture.md`; the source of truth is `context.md`.

Legend: **P0** = blocks the MVP demo / product story · **P1** = core product · **P2** = polish / research.

---

## P0 — Finish the MVP contract

### Backend & persistence
- [x] **PostgreSQL** persistence done (Supabase hosted Postgres via Session-pooler `DATABASE_URL` in local `.env` — the only database, no local Postgres; SQLAlchemy schema for `accounts`, `transactions`, `account_features`, `network_alerts`, `investigations`, `evidence`, `audit_logs` + `datasets`/`analyses`/`network_members`; uploads/analyses written via `DATABASE_URL`, API cache-miss reads rebuilt from PostgreSQL so ids survive restarts; in-memory fallback retained when the DB is down).
- [x] **Neo4j graph load done** (deployment decided: **local Docker service for Neo4j only** — `docker-compose.yml`, `./run.sh neo4j-up|neo4j-load|neo4j-down`; Supabase stays the record of truth). Dataset-scoped schema `(:Account)-[:TRANSFER{transaction_id, amount, timestamp, t, channel}]->(:Account)` + `(:Account)-[:IN_NETWORK]->(:Network)` with TAMR risk props; explicit replace-per-dataset load from CSV or Supabase (`backend/app/core/load_neo4j.py`, `services/graph_persistence.py`); verified synthetic load 2,000 accounts / 40,637 transfers / 6 networks. NetworkX kept for batch/algorithm work. **API graph queries + analysis dual-write done** (`/api/graph/*`, background mirror after `/api/analysis/run`, viewer expand/trace). **Next:** dedupe cycle rounds in `/api/graph/cycles`, keep per-analysis history in Neo4j (loader replaces per dataset), prune stale datasets.
- [x] **Frontend-ready API:** CORS for the Next.js dev origin, `GET /api/analyses`, `GET /api/overview` (Overview screen data), `/api/graph/cycles` deduplicated.
- [ ] Replace `create_all` schema creation with **Alembic migrations** before the schema changes further (initial migration = current 10-table schema in `backend/app/models/tables.py`).
- [x] `POST /api/cases` — create an investigation case from a network (+ list/get/PATCH status & notes). Account-level cases still open.
- [x] `GET /api/cases/{id}/report` (JSON or `?format=md`) — generated an investigation report from stored evidence (accounts, paths, patterns, anomaly factors, risk components).
- [~] Split `backend/app/main.py`: partially done — `core/database.py`, `models/tables.py`, `services/persistence.py`, `services/cases.py`, `api/graph.py`, `api/cases.py` and `schemas/cases.py` extracted. Remaining: move the original routes (upload, analysis, networks, accounts, paths, alerts) out of `main.py` into `api/` and add pydantic request/response models in `schemas/` for them.
- [ ] Background jobs for long analyses (Celery + Redis): pipeline compute is ~3 s at 40k transactions, but end-to-end `./run.sh test` against Supabase took ~2m46s (cloud bulk inserts via the pooler), so persistence — not compute — is the current bottleneck to async-ify/batch. **Deferred by decision (2026-12-06):** not being worked on for now; first step when revisited is bulk-loading (COPY) instead of batched INSERTs.

### Frontend (Next.js + TypeScript)
- [x] Scaffold the Next.js app (`frontend/`) with the design direction: deep navy/black, clean typography, subtle borders, cyan = normal, amber = suspicious, red = high-priority, minimal animation, no generic AI gradients.
- [x] **Intelligence Overview** screen: transactions analysed, networks detected, high-priority alerts, accounts requiring investigation, network activity charts.
- [~] **Network Explorer**: done: Cytoscape graph, risk colours, transfer edges, account expansion (Neo4j), path tracing (Neo4j), community colouring, open case. Remaining: time filters (needs per-edge timestamps in `/api/networks/{id}`).
- [x] **Account Intelligence**: `/accounts` (lookup + top alerts) and `/accounts/[accountId]` (risk breakdown, factors, chain/cycle evidence, volume totals, transaction history via `GET /api/accounts/{id}/transactions`). Connected accounts remain in the Explorer's expand/graph views.
- [x] **Investigation Workspace**: `/investigations` (case list + status filter) and `/investigations/[caseId]` (status/notes editing, network summary, accounts, internal edges, chain/cycle evidence, timeline, report JSON/.md downloads).
- [x] **Admin login + TRACE-internal controls**: optional (never required to browse); top-right “Admin login” in the header, env-configured user (`ADMIN_USERNAME`/`ADMIN_PASSWORD`, dev default `admin`/`admin123`), HMAC bearer tokens. Admins can hold/release/report-as-risk an account or hold a specific transaction (`/api/admin/*`, `account_controls` table + audit log). These are recorded flags inside TRACE only — TRACE never stops/freezes real bank transfers (analyst-support rule).
- [x] **Model Evaluation**: `/evaluation` page (algorithm comparison, network-level metrics, per-ring coverage, caveats) served read-only from `experiments/results*.json` via `GET /api/evaluation[/{name}]`; values are shown exactly as computed. Re-run with `./run.sh eval`.

---

## P1 — Differentiating features

### Network behaviour fingerprinting
- [ ] Per-account behavioural fingerprint (in/out ratios, unique counterparties, velocity, bursts, historical behaviour).
- [ ] Detect behaviour changes and possible role changes inside a network.

### Network evolution detection
- [ ] Graph snapshots for the 1h / 24h / 7d / 30d windows.
- [ ] Compare snapshots: emerging communities, new relationships, increasingly active clusters, bridges, flow changes.

### Evidence-first AI investigation assistant
- [ ] Retrieval over stored evidence ("Why was this network flagged?" → connected accounts, paths, graph patterns, anomalies, risk components).
- [ ] Optional **local** LLM summarisation of retrieved evidence. The LLM must never invent transactions, relationships or criminality claims.

---

## P1 — Model quality and honest evaluation

- [ ] **Multi-seed evaluation** with confidence intervals (generate several seeds, report mean ± CI).
- [ ] **Chronological train/validation/test split**; compute features only from information available at prediction time (no future leakage).
- [ ] Hold out generated scenarios / account groups where possible.
- [ ] Evaluate account-level and network-level performance separately (already partly done).
- [ ] Investigate network impurity (purity ≈ 0.75): which legitimate accounts get pulled in, and whether grouping or Sf thresholds are the cause.
- [ ] Reduce chance chains in legitimate traffic (main Sf false-positive source; hubs have many candidate predecessors).
- [ ] Track more than the best predecessor per transfer (currently some cycles / branching chains are missed).
- [ ] Calibrate network coefficients (α, β, γ) on held-out scenarios; do **not** tune TAMR weights on the same data used to report results.
- [ ] Record any parameter change and the dataset used in the `context.md` Decisions log.

---

## P2 — Data and research

- [ ] Make **IBM AMLSim** the primary dataset (already have adapter + a processed copy; document generation config and benchmark on it).
- [ ] Integrate **PaySim** for transaction-level anomaly experiments (not a mule-network dataset).
- [ ] Optional: BankSim, Elliptic (graph-learning benchmark only).
- [ ] Add **Local Outlier Factor** alongside Isolation Forest.
- [ ] Move Isolation Forest into `intelligence/anomaly/` (currently empty) and add further models there.
- [ ] **XGBoost** experiment (supervised, only after the chronological split exists).
- [ ] **Graph Neural Network** experiment (PyTorch Geometric), e.g. node classification on the transaction graph.

---

## P2 — Engineering quality

- [~] Automated tests: ingestion validation, graph signals, chain/path detection, behaviour, TAMR fusion/grouping, pipeline, evaluation, generator, AMLSim adapter done (`tests/unit`, 138 passed); admin login/controls, account transactions and evaluation endpoint API tests done (`tests/api`, SQLite). Still open: remaining API endpoints, `/api/graph/*` (needs a Neo4j fixture), cases lifecycle + report.
- [ ] Automated regression tests for what is currently only manually verified: PostgreSQL persistence (upload/analysis rows land in DB), DB-down in-memory fallback (`/api/health` + upload still works), and restart survival (clear caches → old `analysis_id`/`dataset_id` still resolve from PostgreSQL).
- [ ] (Optional) In-app database browser page (e.g. `/db` viewer): today the DB is inspected via the Supabase Dashboard Table Editor, psql over the pooler `DATABASE_URL` (`\d`, SQL queries), or a GUI client using the Supabase connection details from `.env`; there is no DB page in the TRACE UI.
- [ ] CI pipeline (lint + tests + eval smoke).
- [ ] Viewer: remove CDN dependency (bundle Cytoscape locally), visual QA.
- [ ] Scale check on million-row data before PaySim-sized runs (compute ~3–5 s at 40k transactions; end-to-end with Supabase inserts ~2m46s at 40k — measure pooler insert throughput/batch size before scaling).
- [ ] Keep datasets, credentials and sensitive records out of Git.

---

## Suggested team split (from context.md)

| Member | Area | Next tasks |
|---|---|---|
| Dev 1 | Graph algorithms | Snapshot comparison, temporal motifs, reduce false chains, AMLSim testing |
| Dev 2 | ML & risk fusion | Multi-seed eval + CIs, LOF, chronological split, coefficient calibration, fingerprints |
| Dev 3 | Backend & data | PostgreSQL ✅ done; Neo4j load ✅ done; Cases/reports ✅ done; next: Alembic, finish split of `main.py`, background jobs |
| Dev 4 | Frontend | Next.js app, five screens, Cytoscape explorer, Recharts |

---

## Demo-critical order (recommended)

1. Multi-seed evaluation with confidence intervals (protects every number on the slides; the Evaluation screen already renders `results*.json`, so intervals can be added to it directly).
2. One differentiator demonstrably working end-to-end (evolution or fingerprinting).
3. Hardening: Alembic migrations, finish the `main.py` split, tests/CI, persistence speed (deferred), Explorer time filters.
