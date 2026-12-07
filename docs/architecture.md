# TRACE — Architecture

Financial Crime Network Intelligence Platform. Analyst-support system: scores rank accounts for review and are not findings of wrongdoing.

This document describes the system **as built today** (milestone 1) and the target architecture it is designed to grow into.

---

## 1. Design principles

1. Network-level detection, not isolated transaction classification.
2. Real graph algorithms and real ML — no hardcoded outputs.
3. Every risk score is explainable and traceable to transaction IDs / graph evidence.
4. Evidence-based propagation only: an account is never flagged just because it transacted with a risky one.
5. Observed transfer paths are **not** fund attribution (money is fungible).
6. Graph patterns (hubs, cycles) are not proof of crime.
7. Synthetic data is always labelled synthetic.
8. Modular monolith, local processing, no paid APIs or cloud dependencies.
9. No LLM as a source of evidence.
10. Datasets, credentials and sensitive records stay out of Git.

---

## 2. High-level architecture (current)

```
                    ┌─────────────────────────────────────────────┐
                    │              FastAPI (backend/app/main.py)  │
  CSV upload ──────▶│  POST /api/data/upload                      │
                    │    └─ intelligence/ingestion/loader.py      │
                    │       validate + normalise → DataFrame      │
                    │                                             │
                    │  POST /api/analysis/run                     │
                    │    └─ intelligence/pipeline.py  (run)       │
                    │       ├─ graph/signals.py      build_graph  │
                    │       ├─ features/behaviour.py account_/    │
                    │       │                        passthrough_ │
                    │       │                        features,    │
                    │       │                        IsolationForest│
                    │       ├─ temporal/chains.py    find_chains, │
                    │       │                        chain_evidence│
                    │       ├─ graph/signals.py      structural_  │
                    │       │                        signals      │
                    │       ├─ risk/tamr.py          fuse,        │
                    │       │                        group_networks,│
                    │       │                        network_risk  │
                    │       └─ temporal/paths.py     find_paths   │
                    │                                             │
                    │  GET /api/networks, /networks/{id},          │
                    │      /accounts/{id}, /accounts/{id}/neighbors│
                    │      /paths, /alerts, /analysis/status/{id}  │
                    │                                             │
                    │  GET /  → frontend/viewer.html              │
                    └─────────────────────────────────────────────┘
                        storage: Supabase PostgreSQL + in-memory cache; Neo4j mirror (see §4)
```

- **Backend:** Python + FastAPI app (`backend/app/main.py`) with routers in `backend/app/api/` (graph, cases); Supabase PostgreSQL is the record of truth with an in-memory cache fallback; Neo4j is a graph mirror.
- **Intelligence layer:** importable Python package (`intelligence/`) that does all detection; the backend only orchestrates.
- **Frontend:** Next.js app in `frontend/` (Overview, Network Explorer; dev server :3000, API allows it via CORS) plus the single-file viewer (`frontend/viewer.html`, served at `/` by the API; needs internet for the Cytoscape CDN).
- **Runtime:** `run.sh` (setup / data / eval / api / test) or the three commands in the README.

---

## 3. Repository layout

```
mooney-mule-network-trace/            (repo root == TRACE/)
├── architecture.md                   this file
├── workdone.md                       what is complete
├── whattodo.md                       prioritised backlog
├── context.md                        team handoff / single source of truth
├── README.md                         run instructions, results, limitations
├── run.sh                            all|setup|data|eval|api|test runner
├── backend/
│   ├── requirements.txt              fastapi, uvicorn, python-multipart,
│   │                                 pandas, numpy, networkx, scikit-learn, httpx,
│   │                                 sqlalchemy, psycopg, python-dotenv, neo4j
│   └── app/                          main.py (core routes), api/ (graph.py, cases.py),
│                                     core/ (database, graph_database, load_neo4j),
│                                     models/tables.py, schemas/, services/
├── docker-compose.yml                local Neo4j
├── intelligence/                     detection logic (importable package)
│   ├── pipeline.py                   end-to-end orchestration
│   ├── ingestion/                    loader.py (validation), generator.py
│   │                                 (synthetic data), amlsim_adapter.py
│   ├── graph/signals.py              graph build, communities, centrality
│   ├── temporal/                     chains.py, paths.py
│   ├── features/behaviour.py         account features, Isolation Forest, pass-through
│   ├── anomaly/                      (empty placeholder)
│   ├── risk/tamr.py                  fusion, grouping, network risk, explanations
│   └── evaluation/                   run.py (experiments), diagnose_amlsim.py
├── frontend/                         Next.js app (app/, components/, lib/) + viewer.html (minimal Cytoscape viewer)
├── datasets/
│   ├── raw/                          transactions.csv, accounts.csv, alerts.csv
│   └── processed/
│       ├── synthetic_v1/             transactions.csv, accounts.csv, ground_truth.json
│       └── amlsim_v1/                transactions.csv, accounts.csv,
│                                     ground_truth.json, summary.json
└── experiments/                      results.json, results_amlsim.json
```

---

## 4. Data model

### Canonical transaction schema (CSV upload)

| Column | Required | Notes |
|---|---|---|
| transaction_id | yes | unique; duplicates rejected |
| source_account | yes | |
| destination_account | yes | self-transfers rejected |
| amount | yes | must be > 0 |
| timestamp | yes | parseable datetime |
| transaction_type | no | defaults to `TRANSFER` |
| channel | no | defaults to `UNKNOWN` |
| label | no | optional; the pipeline never reads it |

The loader (`intelligence/ingestion/loader.py`) validates and normalises, returning rejection counts alongside the cleaned DataFrame.

### Graph representation

Directed temporal graph `G(t) = (V, E(t), X(t))`:

- `V` = accounts
- `E` = directed transfers `(u, v, amount, timestamp, channel)`
- `X` = account/transaction attributes

The pipeline graph is a `networkx.DiGraph` aggregated per account pair (summed amount, count, first/last time). Raw transactions stay in the DataFrame. Planned analysis windows: 1h, 24h, 7d, 30d (not yet implemented as snapshots).

### Persistence (Supabase PostgreSQL + local Neo4j graph mirror)

Supabase hosted PostgreSQL (Session pooler via `DATABASE_URL` in git-ignored `.env`; `./run.sh db-init`), SQLAlchemy models in `backend/app/models/tables.py`. No local database. Uploads persist `datasets`, `accounts`, `transactions`; analyses persist `analyses`, `account_features` (behaviour features + TAMR signals + factors), `network_alerts`/`network_members`, `evidence` (chain/cycle transaction IDs) and `audit_logs`. On an in-memory cache miss the API rebuilds dataset/analysis results from PostgreSQL (`backend/app/services/persistence.py::load_dataset/load_analysis`), so ids survive restarts; the cache remains as fallback if PostgreSQL is down (`GET /api/health` reports status). `investigations` table exists ahead of the cases endpoints.

PostgreSQL tables: `datasets`, `accounts`, `transactions`, `analyses`, `account_features`, `network_alerts`, `network_members`, `investigations`, `evidence`, `audit_logs`.

Neo4j (local Docker via `docker-compose.yml`, `./run.sh neo4j-up`; Browser :7474, Bolt :7687) is an explicit, replace-per-dataset mirror loaded by `backend/app/core/load_neo4j.py` + `backend/app/services/graph_persistence.py` — from a CSV (+ optional pipeline analysis) or from Supabase by `dataset_id`/`analysis_id`. It is also mirrored after every `POST /api/analysis/run` by a FastAPI background task (`main.py::_mirror_graph`, best-effort, failures logged); each run replaces that dataset's graph, so Neo4j holds only the latest analysis per dataset.

Neo4j schema (dataset-scoped; uniqueness on `(dataset_id, account_id)` and `(dataset_id, analysis_id, network_id)`):

```cypher
(:Account {dataset_id, account_id, account_type, created_at, first_seen, last_seen,
           risk, sg, sb, st, sf, community, community_size, ev_depth, in_temporal_cycle})
  -[:TRANSFER {dataset_id, transaction_id, amount, timestamp, t, transaction_type, channel}]->
(:Account)
(:Account)-[:IN_NETWORK {risk}]->(:Network {dataset_id, analysis_id, network_id, size, risk, mean_risk, p90_risk, coordination, internal_volume})
```

Supabase PostgreSQL holds the records of truth; Neo4j holds the graph for Cypher/graph queries (Browser or driver); NetworkX is used for algorithm experimentation and batch analysis. `GET /api/health` reports both stores. Verified synthetic load: 2,000 accounts, 40,637 transfers, 6 networks / 78 members, ~8s.

---

## 5. Detection pipeline

`intelligence/pipeline.py::run(tx, chain_kw=None, pt_window_s=12h)`:

1. **Build graph** (`graph/signals.py`) — aggregate directed account graph.
2. **Behavioural features** (`features/behaviour.py`) — velocity, amount stats, counterparties, ratio, bursts, degree (log-scaled; account age deliberately excluded).
3. **Pass-through features** (`features/behaviour.py`) — for each incoming transfer, whether ≥80% of its amount left within 12h.
4. **Chains and cycles** (`temporal/chains.py`) — time-ordered edge DP:
   - extend a chain if the account received a transfer within the last 6h
   - amount between 0.4x and 1.02x of the incoming amount
   - minimum link value 2,000; depth capped at 6
   - cycle flagged when returning to the start after 3+ hops; back-and-forth ignored
5. **Chain evidence** (`temporal/chains.py`) — per-account longest depth, path transaction IDs, cycle edges.
6. **Structural signals** (`graph/signals.py`) — Louvain communities, betweenness (sampled k=300), degree, temporal-cycle membership.
7. **Isolation Forest** (`features/behaviour.py`) on the behavioural feature matrix → `Sb`.
8. **Signal normalisation to 0–100:**
   - `St` = 100 × forwarded fraction × min(forwarded count, 3)/3
   - `Sf` = min(100, 25 × (longest chain depth − 1))  → 2 hops = 25 … 6 hops = 100
   - `Sg` from structural signals
9. **TAMR fusion** (`risk/tamr.py`): `R(i) = 0.30·Sg + 0.25·Sb + 0.25·St + 0.20·Sf`
10. **Network grouping** (`risk/tamr.py`) — accounts are linked only by transfers lying on 3+ hop chains; each account needs its own risk in the top 8% to stay; a component needs ≥3 members and at least one account in the top 3%.
11. **Network risk**: `R(C) = 0.4·Mean + 0.4·P90 + 0.2·Coordination`, where coordination = share of outgoing volume that stays inside the network.
12. Returns graph, scores DataFrame, networks, evidence maps and an explain function.

TAMR weights and chain parameters are hypotheses, not validated values (see `context.md` §18 Decisions log).

---

## 6. API surface

All routes are under `/api`; most take `analysis_id` as a query parameter. Analyses persist in PostgreSQL and are restored on a cache miss. `/api/graph/*` routes take `dataset_id` and read from Neo4j.

| Endpoint | Status | Notes |
|---|---|---|
| POST `/api/data/upload` | done | multipart CSV → `dataset_id` + validation report |
| POST `/api/analysis/run` | done | synchronous, ~3 s for 40k transactions |
| GET `/api/analysis/status/{id}` | done | |
| GET `/api/networks` | done | summary list |
| GET `/api/networks/{id}` | done | accounts, edges, transaction IDs, caveat |
| GET `/api/accounts/{id}` | done | risk, components + weighted contributions, factors, chain/cycle evidence, community |
| GET `/api/accounts/{id}/neighbors` | done | in/out neighbours |
| GET `/api/paths` | done | bounded timestamp-aware path search (max 6 hops) |
| GET `/api/alerts` | done | ranked accounts by risk |
| GET `/api/graph/datasets`, `/alerts`, `/networks`, `/networks/{id}` | done | Neo4j-backed, take `dataset_id` |
| GET `/api/graph/accounts/{id}/neighbors`, `/expand` | done | in/out counterparties; 1-3 hop expansion |
| GET `/api/graph/paths`, `/cycles` | done | time-ordered path search (≤5 hops) and cycles via Cypher (cycles deduplicated per account set) |
| GET `/api/analyses`, `/api/overview` | done | list analyses; Overview stats computed in SQL from PostgreSQL |
| GET `/api/evaluation`, `/api/evaluation/{name}` | done | read-only view of `experiments/results*.json` (Model Evaluation screen) |
| POST `/api/cases`, GET `/api/cases`, GET/PATCH `/api/cases/{id}` | done | cases on `investigations`; audited |
| GET `/api/cases/{id}/report` | done | evidence report from PostgreSQL, JSON or `?format=md` |

FastAPI auto-docs are served at `/docs`; the viewer is served at `/`.

---

## 7. Datasets

| Dataset | Location | Role |
|---|---|---|
| Synthetic generator | `intelligence/ingestion/generator.py` → `datasets/processed/synthetic_v1` | Current evaluation data: 2,000 accounts, ~40,600 transactions, 57 planted mule accounts in 6 rings (4 layering chains, 2 cycles), plus marketplace hubs and payroll bursts as hard negatives. Ground truth is a separate file so the pipeline cannot see labels. |
| IBM AMLSim | `intelligence/ingestion/amlsim_adapter.py` → `datasets/processed/amlsim_v1` | Planned primary dataset (converted output). |
| PaySim | not integrated | Secondary, anomaly experiments only. |
| BankSim / Elliptic | not integrated | Optional benchmarks. |

---

## 8. Evaluation

`intelligence/evaluation/run.py` compares four methods at a fixed alert budget (top 3% of accounts, chosen in advance, not from labels):

- E1 rule-based baseline
- E2 behavioural ML (Isolation Forest)
- E3 graph intelligence (Sg)
- E4 TRACE hybrid (TAMR)
- plus ablations: temporal pass-through only (St), chain only (Sf)

Metrics: PR-AUC, precision, recall, F1, FPR, network recall (ring found if ≥50% of members sit in one detected network), best-match Jaccard, network purity, pipeline latency. Output: `experiments/results.json` (`results_amlsim.json` for the AMLSim run).

---

## 9. Design decisions and constraints

| Decision | Reason |
|---|---|
| Hybrid graph + ML + behavioural, network-level | Project direction |
| Own synthetic generator as interim dataset | AMLSim not reachable from the build environment |
| Network grouping only on chain-evidence edges | Plain adjacency merged all six rings into one giant network |
| Chain window 6h, min value 2,000, evidence depth 3+ | Reduced chance chains; tuned after viewing results on synthetic data, so results are optimistic |
| Account age excluded from features | Avoid a trivially easy synthetic signal |
| In-memory first, then PostgreSQL record of truth + Neo4j mirror | Keep the monolith simple until the pipeline was proven, then add persistence and graph queries |

---

## 10. Known limitations

- Synthetic data only so far; the detector and generator share assumptions (fast forwarding, split amounts, cycles).
- Single seed, no confidence intervals, no chronological train/test split.
- Chain parameters were adjusted on the same dataset used for reporting → optimistic numbers.
- Isolation Forest alone ranks hubs and payroll accounts as most unusual (0 precision at the budget) — an honest finding.
- Networks have purity ≈ 0.75; some non-mule accounts get pulled in.
- Only the best predecessor per transfer is tracked, so some cycles/branching chains are missed.
- Betweenness is sampled (k=300).
- Viewer needs internet for the Cytoscape CDN and has not been visually tested.
- No Next.js UI yet (single-file viewer). Cases are network-level only. Neo4j keeps only the latest analysis per dataset, and `/api/graph/cycles` returns one entry per cycle round.
