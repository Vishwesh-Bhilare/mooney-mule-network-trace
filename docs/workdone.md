# TRACE — Work Done

Status: **Milestone 1 complete** (end-to-end MVP pipeline working) + **PostgreSQL persistence complete** (Supabase hosted Postgres — record of truth; write + DB-backed reads after restart) + **Neo4j graph mirror complete** (local Docker; explicit load + background dual-write + Cypher API + viewer expand/trace) + **investigation cases + evidence reports complete** + **all five Next.js screens complete** (Overview/review queue, Network Explorer, Account Intelligence, Investigation Workspace, Model Evaluation) + **admin flagged-network queue + cyber-crime complaint workflow**, **fund-flow simulator** and **route tracker** (implemented in the working tree on 2026-12-08, not yet committed — see §15–§18) + **multi-seed evaluation** and **AMLSim chain-link investigation**. Last updated: 2026-12-08. Test suite: **210 passed** (`pytest tests -q`, 2026-12-08).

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
- [x] Time-respecting chain and cycle detection by edge DP (6h window, ≥2,000 minimum transfer, 0.4x–1.02x amount ratio, depth ≤ 6, back-and-forth ignored; 3-account cycles flagged since the 2026-12-08 walk-back fix, see §18) — `intelligence/temporal/chains.py`.
- [x] Bounded timestamp-aware path search for investigation (≤6 hops) — `intelligence/temporal/paths.py`.
- [x] Behavioural features: velocity, amount stats, unique counterparties, in/out ratio, burst patterns, degree (log-scaled; account age deliberately excluded).
- [x] Temporal pass-through features (≥80% of an incoming amount re-sent within 12h; outgoing volume allocated FIFO and consumed once — double-count fixed 2026-12-08, see §18).
- [x] Isolation Forest anomaly scoring.
- [x] TAMR fusion `R(i) = 0.30·Sg + 0.25·Sb + 0.25·St + 0.20·Sf` with per-component weighted contributions.
- [x] Evidence-linked network grouping (chain-evidence edges only; top 8% self-risk to stay; ≥3 members; ≥1 member in top 3%).
- [x] Network risk `R(C) = 0.4·Mean + 0.4·P90 + 0.2·Coordination` (coordination = share of outgoing volume staying inside the network).
- [x] Per-account plain-language explanations with chain/cycle evidence transaction IDs.
- [x] End-to-end orchestration — `intelligence/pipeline.py`.

## 4. Backend API + viewer

- [x] FastAPI app (`backend/app/main.py` + routers in `backend/app/api/`) with Supabase PostgreSQL persistence + in-memory cache (fallback only if Supabase is unreachable; see §6):
  - `POST /api/data/upload`
  - `POST /api/analysis/run`
  - `GET /api/health` (PostgreSQL status: `postgresql` or `unavailable (in-memory fallback)`)
  - `GET /api/analysis/status/{id}`
  - `GET /api/networks`, `GET /api/networks/{id}` (accounts, edges, transaction IDs, caveat)
  - `GET /api/accounts/{id}`, `GET /api/accounts/{id}/neighbors`, `GET /api/accounts/{id}/transactions` (history + in/out totals; see §12)
  - `GET /api/paths` (observed sequences, explicitly not fund attribution)
  - `GET /api/alerts`
  - `GET /api/graph/*` (Neo4j-backed; see §8)
  - `POST/GET/PATCH /api/cases[/{id}]`, `GET /api/cases/{id}/report` (see §9)
  - `GET /api/analyses`, `GET /api/overview` (SQL-computed; §12)
  - `POST /api/admin/login`, `GET /api/admin/me|controls`, `POST /api/admin/accounts/{id}/hold|release|report-risk`, `POST /api/admin/transactions/{id}/hold` (TRACE-internal admin controls; §12)
  - `GET /api/admin/queue`, `POST /api/admin/networks/{id}/hold|release|attention-report`, `GET /api/admin/networks/{id}/complaint`, `GET /api/admin/complaints[/{id}]`, `POST /api/admin/complaints/{id}/verify|file`, `GET /api/admin/complaints/{id}/report[?format=md]` (admin queue + complaint workflow; §15, working tree)
  - `GET /api/evaluation[/{name}]` (read-only `experiments/results*.json`; §14)
  - `GET /api/route/graph`, `POST /api/route/track` (route tracker; §17, working tree)
  - `GET /api/simulate/modes`, `POST /api/simulate` (fund-flow simulator, stateless; §16, working tree)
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
| **E4 TRACE hybrid (TAMR)** | **0.967** | **0.933** | **0.982** | **0.957** | 0.0021 |
| ablation: temporal pass-through only (St) | 0.798 | 0.717 | 0.754 | 0.735 | 0.0087 |
| ablation: chain only (Sf) | 0.731 | 0.733 | 0.772 | 0.752 | 0.0082 |

Network level: ring recall = 1.00, mean best Jaccard = 0.75, networks detected = 6, mean purity = 0.75.

> These figures are optimistic: synthetic data, and chain parameters were tuned after viewing results on the same dataset. Always regenerate from `experiments/results.json` rather than quoting this file. The TAMR/St figures above are from the 2026-12-08 re-run after the detection fixes in §18 (previously 0.972 / 0.830); a 4-seed spread is in §18.

### Multi-seed check (2026-12-08, working tree)

- [x] `intelligence/evaluation/multi_seed.py` → `experiments/results_multiseed.json`: fresh synthetic data per seed (11/42/101/2026, pipeline not tuned on them). TAMR PR-AUC **0.9824 ± 0.0088** [0.9707..0.9915], precision@3% 0.9333 on every seed, F1 0.9573 ± 0.0058, network recall@50% 1.0 on all seeds, mean Jaccard 0.709 ± 0.055, mean purity 0.740 ± 0.007.

## 6. PostgreSQL persistence (Supabase hosted — only database)

Decision: **Supabase hosted PostgreSQL** via Session-pooler `DATABASE_URL`. There is no on-machine database (the earlier setup was removed completely — no service, volume, or fallback config). Supabase API keys live only in the git-ignored local `.env`. The Neo4j mirror followed in §7-§8.

- [x] Hosted infrastructure — Supabase managed Postgres reached via its pooler `DATABASE_URL` in `.env`; tables created with `./run.sh db-init`. No local database process/service is run.
- [x] Config — `.env.example` committed (`.env` git-ignored, `!.env.example` exception in `.gitignore`) with Supabase placeholders only; real `DATABASE_URL` (pooler URI) and API keys exist solely in the local `.env`. `postgres://`/`postgresql://` URLs are normalised to psycopg v3 in code.
- [x] Dependencies — `sqlalchemy`, `psycopg[binary]`, `python-dotenv` added to `backend/requirements.txt`.
- [x] Connection layer — `backend/app/core/database.py`: engine (`pool_pre_ping`), `SessionLocal`, declarative `Base`, `get_db`, `init_db()` (`create_all`), `db_status()` (`SELECT 1`, never raises); repo-root `.env` loaded when available.
- [x] Schema — `backend/app/models/tables.py` (**12 tables** as of 2026-12-08; originally 10, plus `account_controls` in §12 and `cyber_complaints` in §15): `datasets`, `accounts` (composite PK `dataset_id + account_id`), `transactions` (composite FKs to accounts, unique per dataset+`transaction_id`, indexes on accounts/timestamp), `analyses`, `account_features` (behaviour features + TAMR `Sg/Sb/St/Sf/c_* /R` + community + `ev_depth` + `factors` JSONB), `network_alerts`, `network_members`, `evidence` (chain/cycle `tx_ids` JSONB), `investigations`, `account_controls`, `cyber_complaints`, `audit_logs`.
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

Not part of this step (still open, see `whattodo.md`): Alembic migrations (schema is still created with `create_all`), in-app database browser page. Since completed after this step: Neo4j load (§7–§8), cases/report endpoints (§9).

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

Not part of this step (done next in §8): API endpoints serving graph queries from Neo4j, automatic dual-write of API analyses to Neo4j. Still not done: Neo4j Aura deployment, evidence nodes, pruning stale datasets / keeping per-analysis history (loader replaces per dataset).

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

Also in the Explorer: *Trace path from here* (click a second account; shortest time-ordered path from `/api/graph/paths` highlighted red, hops and transaction ids listed) and a *Colour by risk / community* toggle. Not built yet in the Explorer: time filters (needs per-edge timestamps from `/api/networks/{id}`). Account Intelligence, Investigation Workspace and Model Evaluation followed in §12–§14.

---

## 12. Account Intelligence, Investigation Workspace, admin controls (2026-12-07)

- [x] **Account Intelligence** — `/accounts` (lookup + top alerts) and `/accounts/[accountId]` (risk breakdown, factors, chain/cycle evidence, volume totals, transaction history via `GET /api/accounts/{id}/transactions`, `backend/app/api/accounts.py`).
- [x] **Investigation Workspace** — `/investigations` (case list + status filter) and `/investigations/[caseId]` (status/notes editing, network summary, accounts, internal edges, chain/cycle evidence, timeline, report JSON/.md downloads).
- [x] **Review-queue data** — `GET /api/analyses` / `GET /api/overview` backing the Overview screen (`backend/app/api/overview.py`, `tests/api/test_review_queue_data.py`).
- [x] **Admin login + TRACE-internal controls** (`backend/app/core/security.py`, `backend/app/api/admin.py`, `backend/app/services/admin_controls.py`, `account_controls` table): optional (never required to browse); env-configured user (`ADMIN_USERNAME`/`ADMIN_PASSWORD`), HMAC bearer tokens; hold/release/report-as-risk an account or hold a specific transaction, audit-logged. **Hardening (2026-12-08, working tree): the dev default password `admin`/`admin123` was removed** — with `ADMIN_PASSWORD` unset, login always fails and no token verifies (`_secret()` returns `None`; `.env.example`, Header text and `tests/api/test_admin.py::test_no_default_password_when_env_unset` updated). TRACE-internal flags only — TRACE never stops/freezes real bank transfers.

## 13. UI redesign — review queue, money trail, layered map (2026-12-07)

- [x] Reference-style redesign of `/` (review queue), `/explorer`, `/accounts/[accountId]` and `/investigations/[caseId]`: money-trail view, layered map, account/case detail rework (`frontend/app/explorer/page.tsx`, `globals.css`, `lib/format.ts`).
- [x] **Money-trail replay (2026-12-08, working tree):** Play/Pause + time slider + running total in the Explorer; faded transfers are later in the replay. Explicitly a replay of observed transfers — not a simulation or fund tracing. No backend change.
- [x] **Timestamp formatting fix (2026-12-08, working tree):** naive timestamps (from the normalised DataFrame) are displayed as written instead of browser-local→UTC shift (`frontend/lib/format.ts::parts`); case reports now carry the internal-transfer date range (`first_tx`/`last_tx` in `backend/app/services/cases.py`).
- [x] **Layered-map cycle edges (2026-12-08, working tree):** intra-column (cycle) edges loop around the cards instead of crossing columns.

## 14. Model Evaluation screen (2026-12-07)

- [x] `GET /api/evaluation` (lists `experiments/results*.json`) and `GET /api/evaluation/{name}` (computed results + caveats) in `backend/app/api/evaluation.py`. Read-only: only `results*.json` inside `experiments/` can be requested, NaN/inf are served as null, and numbers are never recomputed or edited.
- [x] `/evaluation` page: algorithm comparison (PR-AUC, precision, recall, F1, false-positive rate at the fixed alert budget, best per column highlighted), network-level metrics (ring recall, mean best Jaccard, networks detected, purity), per-ring coverage and the "read before quoting" caveats (dataset-specific for synthetic vs AMLSim).
- [x] Tests: `tests/api/test_evaluation.py`.

Not built: re-running the evaluation from the UI (use `./run.sh eval`). Multi-seed results now exist (§5/§18) but mean±std presentation on this screen is still to do.

---

## 15. Admin flagged-network queue + cyber-crime complaints (2026-12-08, working tree — not yet committed)

See `docs/admin-complaints.md` for the full flow.

- [x] **Admin queue** — `/admin` + `GET /api/admin/queue` (admin token required): only the model's flagged networks (default risk floor 50), never the full graph; member risks, control counts, latest complaint.
- [x] **Whole-network hold/release** — `POST /api/admin/networks/{id}/hold|release` applies `held`/`released` to every member account (`admin_controls.set_network_status`, audit-logged); new `complaint_filed` control status.
- [x] **Attention complaint report** — `POST /api/admin/networks/{id}/attention-report` + `intelligence/attention_report.py`: NumPy 2-head scaled dot-product self-attention (deterministic seeded projections, **untrained**) over one token per flagged account (TAMR `R,Sg,Sb,St,Sf` + inflow/outflow share, chain depth, cycle membership, in-network degree). Per-account attention received/influence, primary subject = highest influence, strongest pairs annotated with real observed transfers, stored chain/cycle evidence + timeline. Persisted in the new `cyber_complaints` table (`backend/app/services/complaints.py`).
- [x] **Cross-verify + file** — required checklist + notes to verify (reject needs a reason); filing records a `CC-…` reference (or pasted portal reference), marks accounts `complaint_filed`, and the complaint pack (`GET /api/admin/complaints/{id}/report?format=md`) is downloaded for the Cyber Crime portal / bank nodal cell. Real-world action stays with the bank/cyber cell.
- [x] Tests: `tests/api/test_admin_complaints.py`, `tests/unit/test_attention_report.py`.

## 16. Fund-flow simulator (`/simulate`) (2026-12-08, working tree — not yet committed)

See `docs/simulation.md`. Branch context: `feature/fund-flow-simulation`.

- [x] `intelligence/simulation/simulator.py` + `backend/app/api/simulation.py` (`GET /api/simulate/modes`, `POST /api/simulate`): stateless, nothing persisted. Five modes: `direct`, `layered`, `fan_in`, `scatter_gather`, `tree` (branching, depth 1–3, ≤9 leaves).
- [x] Controls: total amount X (₹1,000–₹50 lakh), hop delay (15min–72h in the API), per-hop retention %, repeats; Play animation with live balances (`frontend/app/simulate/page.tsx`).
- [x] Scoring reuses the **same detectors as live data** (`find_chains` 6h window, 12h pass-through): path score 0–100 (Low <50 / Needs review 50–69 / High ≥70) with component breakdown + factors. Delays beyond 6h visibly break chain linkage.
- [x] Tests: `tests/unit/test_simulation.py`, `tests/api/test_simulation_api.py`.

## 17. Route tracker (`/tracker`) (2026-12-08, working tree — not yet committed)

See `docs/route-tracking.md`.

- [x] `intelligence/route_tracking.py` + `GET /api/route/graph`, `POST /api/route/track` in `backend/app/main.py`: select accounts in order on the account graph, or pick source → destination and let the model find the observed path. Gaps are bridged through observed transfers or reported missing — never invented.
- [x] Hop-by-hop tracking: transfers, amounts, dwell/pass-through per account, per-account TAMR, money-mule route prediction (0–100, same bands), and one-click **upstream/downstream** expansion (2 steps, extendable).
- [x] UI: `/tracker` page + route highlighting (numbered rings, red route edges) in `frontend/components/GraphView.tsx`. Every node is a bank account, not presumed to be the scammer's.
- [x] Tests: `tests/unit/test_route_tracking.py`, `tests/api/test_route_tracking_api.py`.

## 18. Detection fixes, multi-seed + AMLSim investigations, demo verification (2026-12-08, working tree — not yet committed)

- [x] **3-account cycles flagged** — `intelligence/temporal/chains.py` walk-back threshold `hops>=3` → `hops>=2` (a tight `A→B→C→A` loop is now a cycle; 2-edge back-and-forth still ignored). The `xfail` in `tests/unit/test_chains.py` was removed and asserts the cycle evidence.
- [x] **Pass-through double-count fixed** — `intelligence/features/behaviour.py::passthrough_features` now allocates outgoing volume FIFO and consumes it once (one outgoing transfer can forward at most its own amount; regression test in `tests/unit/test_behaviour.py`). Synthetic evaluation re-run after both fixes: TAMR PR-AUC 0.9717→**0.9673**, St ablation 0.830→**0.798**, network metrics unchanged (§5).
- [x] **Multi-seed evaluation** — `intelligence/evaluation/multi_seed.py` → `experiments/results_multiseed.json` (summary in §5).
- [x] **AMLSim chain-link investigation** — `intelligence/evaluation/amlsim_tuning.py` → `experiments/results_amlsim_tuning.json`, write-up `docs/amlsim-tuning.md`: the 48h/min-0 rule links 292k hops and merges rings into one 623-account network; amount-equality rules (72–96h, ratio ≥0.9, min_amount=0) cut deep hops 89.7k→7.4k and raise held-out Jaccard ×4.5–22, but recall stays ≤0.077 (fraud amounts ~10–20 excluded by any absolute min_amount; fan-in rings have no chain; TAMR-quantile grouping gate excludes diluted ring accounts). **Decision: pipeline default chain params (6h, min 2,000, ratio 0.4) unchanged** — they match the synthetic data; linking rules are per-dataset.
- [x] **Demo verified end-to-end on a clean clone** (`step1/demo-verification` fixes cherry-picked in): synthetic data → upload (40,637 rows) → analyse (6 networks) → Explorer detail → open case → report JSON/Markdown pass; frontend pages serve 200. Without `DATABASE_URL`, cases correctly return 503.
- [x] **Cases report regression test** — `tests/api/test_cases_report.py`. Full suite 2026-12-08: **210 passed**.

---

## What is explicitly NOT done yet

See `whattodo.md`. Highlights: committing the §15–§18 working-tree batch; finishing the `main.py` split (upload/analysis/networks/paths/alerts/health + route endpoints still there); Alembic migrations (12 tables still created with `create_all`); Explorer time filters; presenting multi-seed intervals on the Evaluation screen; network evolution/snapshots, behavioural fingerprinting, evidence-first LLM assistant; chronological split, fan-in/convergence grouping + seed-gate rework for AMLSim; LOF/XGBoost/GNN experiments; CI pipeline.

## 19. Masking line + two-mode business model (2026-12-19)

See `docs/masking-line.md`.

- [x] `business_model/plans.py`: routing rule (strictly more than 500,000 tx/month → API, else masked report), report price bands (S/M/L), annual plan, indicative API pricing, Indian-grouped ₹ formatting. Only the masked-report mode is marked implemented.
- [x] `masking_line/`: `tokens.py` (shared token format), `vault.py` (encrypted real↔token mapping), `masker.py` (allowlist, tokenise, free-text guard, hard leak check), `unmasker.py`, `report.py`, `analysis_side.py` (refuses unmasked input, never imports the vault), `jobs.py`, `cli.py`, `demo.py`.
- [x] `python -m masking_line mask|analyse|unmask|plans|demo`. Measured: 499,000 rows masks in 9 s, analyses in 53 s.
- [x] Pitch page `/business` rewritten around the two modes, the masking line and the masked-report pricing.
- [x] Tests: `tests/unit/test_masking_line.py` (39). Unit suite: 200 passed. API tests not run in this environment.
- [ ] Known: masked and raw runs agree on network membership up to borderline accounts (see limits in the doc).

## 20. Masking line: UI + API, demo-ready (2026-12-19)

- [x] `backend/app/api/masking.py`: `/api/masking` (config, plans, jobs, TRACE-side analyse/report, demo bank-side mask/sample/unmask). TRACE-side endpoints never read the vault (tested by deleting the bank folder). `TRACE_BANK_DEMO=0` disables the bank side.
- [x] `/masking` page: mode calculator, three-step flow (bank masks, TRACE analyses, bank un-masks), before/after preview, jobs list; masked analysis can be opened in the normal review queue. Sidebar link added.
- [x] `masking_line.jobs.unmask_report` (in-memory), timestamps in reports formatted without nanoseconds, `./run.sh masking-demo`, `.env.example` entries.
- [x] Tests: `tests/api/test_masking_api.py` (24). Full suite: 273 passed. `next build` compiles `/masking` and `/business`.
- [ ] Not verified here: saving the masked analysis to Supabase PostgreSQL (tested with persistence mocked; sandbox had no database).
