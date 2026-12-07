# TRACE — Project Context (team handoff)

**Financial Crime Network Intelligence Platform. Follow the money. Expose the network.**
Problem statement: Money-Mule & Layered Transaction Network Detection (FinTech / AML).

This file is the single source of truth for the team. Read it fully before writing code. Update the "Current state" and "Decisions log" sections when things change.

---

## 1. What we are building

TRACE finds suspicious money-mule **networks** (not just single transactions) by analysing relationships between accounts and how money moves through them. It reconstructs transfer paths and gives investigators explainable evidence.

- Product: B2B enterprise financial-crime intelligence layer for banks, NBFCs, payment providers, FinTechs and AML teams.
- Approach (final): hybrid of graph analytics + machine learning + behavioural analysis.
- Scope (final): whole suspicious networks, not isolated accounts.
- TRACE is an **analyst-support system**. It never freezes accounts or declares anyone a criminal.

Four product modules: Network Intelligence, Behavioural Intelligence, Investigation Workspace, Risk & Compliance Intelligence.

## 2. Core idea: TAMR (Temporal Account-Mule Risk)

A proposed system-level framework, **not** a published or novel algorithm. Four signals, each normalised to 0–100:

| Signal | Meaning | Where computed |
|---|---|---|
| Sg | Graph structural risk (temporal-cycle membership, betweenness, degree) | `intelligence/graph/signals.py` |
| Sb | Behavioural anomaly (Isolation Forest on account features) | `intelligence/features/behaviour.py` |
| St | Temporal pass-through (share of incoming volume re-sent within 12h, needs 3+ forwarded transfers) | `intelligence/features/behaviour.py` |
| Sf | Transaction-flow risk (longest observed forwarding chain through the account) | `intelligence/temporal/chains.py` |

Account risk: `R(i) = 0.30*Sg + 0.25*Sb + 0.25*St + 0.20*Sf`
Network risk: `R(C) = 0.4*Mean + 0.4*P90 + 0.2*Coordination`

**These weights are initial hypotheses, not validated.** Do not tune them on the same data you report results on. Risk must be evidence-based: an account is never flagged only because it transacted with a risky account.

Coordination score = share of a network's outgoing volume that stays inside the network.

## 3. Hard rules (apply to every PR)

1. Real algorithms and real ML, no hardcoded outputs.
2. Never fabricate metrics. Every number shown in UI or slides must come from `experiments/results.json` or a fresh run.
3. Synthetic data is always labelled synthetic. Never present it as real Indian bank data.
4. Every risk score must be explainable and traceable to transaction IDs.
5. Observed transfer paths are **not** fund attribution (money is fungible). Word the UI that way.
6. Graph patterns (hubs, cycles) are not proof of crime. Marketplaces and payroll look similar. Keep the caveats.
7. An LLM may summarise stored evidence but must never be a source of evidence or invent accounts, transactions or criminality claims.
8. No paid APIs or cloud dependencies unless agreed. Prefer local processing.
9. Keep it a modular monolith. No microservices.
10. Keep datasets, credentials and sensitive records out of Git.

## 4. Current state (milestone 1 complete)

Pipeline works end to end: upload CSV, validate, build directed graph, detect chains and cycles, compute the four signals, fuse into TAMR, group into networks, serve through API, view in a minimal Cytoscape page.

Implemented:
- CSV validation and normalisation with rejection counts (`intelligence/ingestion/loader.py`)
- Synthetic data generator with planted rings and hard negatives (`intelligence/ingestion/generator.py`)
- Directed account graph, Louvain communities, betweenness, degree (`intelligence/graph/signals.py`)
- Time-respecting chain and cycle detection by edge DP (`intelligence/temporal/chains.py`)
- Bounded timestamp-aware path search (`intelligence/temporal/paths.py`)
- Behavioural features, pass-through features, Isolation Forest (`intelligence/features/behaviour.py`)
- TAMR fusion, evidence-linked network grouping, explanations (`intelligence/risk/tamr.py`)
- Orchestration (`intelligence/pipeline.py`) and evaluation (`intelligence/evaluation/run.py`)
- FastAPI app (`backend/app/main.py`) with Supabase PostgreSQL persistence (record of truth) and an in-memory cache fallback
- Neo4j graph mirror (local Docker): dataset-scoped load, background dual-write after every analysis, Cypher-backed `/api/graph/*` endpoints (`backend/app/api/graph.py`)
- Investigation cases and evidence reports (`backend/app/api/cases.py`, `services/cases.py`), built only from stored PostgreSQL evidence
- Minimal viewer (`frontend/viewer.html`): network view, expand neighbours and trace path (Neo4j), open case + report
- Next.js app (`frontend/`, `npm run dev` on :3000): Overview and Network Explorer screens

**Not built yet:** Alembic migrations, network evolution / graph snapshot comparison, account behavioural fingerprinting over time, model benchmarking dashboard, local LLM investigation assistant, the remaining Next.js screens (account intelligence, investigation workspace, model evaluation), XGBoost and graph neural network experiments, tests and CI.

## 5. Repository map

```
TRACE/
├── context.md                  this file
├── README.md                   run instructions, results table, limitations
├── docker-compose.yml          local Neo4j (run.sh neo4j-up / neo4j-load / neo4j-down)
├── backend/
│   ├── app/main.py             FastAPI app (upload, analysis, networks, accounts, paths, alerts, health, graph-mirror task)
│   ├── app/api/                graph.py (Cypher routes), cases.py
│   ├── app/core/               database.py, graph_database.py, init_db.py, load_neo4j.py
│   ├── app/models/tables.py    SQLAlchemy schema (10 tables)
│   ├── app/schemas/            pydantic models (cases so far)
│   ├── app/services/           persistence.py, graph_persistence.py, cases.py
│   └── requirements.txt
├── frontend/viewer.html        minimal Cytoscape viewer (placeholder for the Next.js app)
├── intelligence/               all detection logic, importable as a package
│   ├── ingestion/              loader.py, generator.py
│   ├── graph/                  signals.py
│   ├── temporal/               chains.py, paths.py
│   ├── features/               behaviour.py
│   ├── anomaly/                (empty, Isolation Forest currently lives in features/behaviour.py)
│   ├── risk/                   tamr.py
│   └── evaluation/             run.py
├── datasets/processed/synthetic_v1/   transactions.csv, accounts.csv, ground_truth.json
├── experiments/results.json    latest computed metrics
└── docs/
```

## 6. Run it

Run all commands from the `TRACE/` folder. Python 3.13 and Node 22 were used.

```
pip install -r backend/requirements.txt
python3 -m intelligence.ingestion.generator     # SYNTHETIC data -> datasets/processed/synthetic_v1
python3 -m intelligence.evaluation.run          # metrics -> experiments/results.json
uvicorn backend.app.main:app --reload           # viewer at /, API docs at /docs
./run.sh db-init                                # create Supabase tables (needs DATABASE_URL in .env)
./run.sh neo4j-up                               # local Neo4j (needs NEO4J_PASSWORD in .env)
./run.sh neo4j-load                             # mirror a dataset into Neo4j (API analyses are mirrored automatically)
```

Then open the viewer, upload `datasets/processed/synthetic_v1/transactions.csv`, click Analyse, click a network. Click an account to expand its neighbours or trace a path; **Open case + report** creates an investigation case.

## 7. Data

Canonical transaction schema (upload CSV):

| Column | Required | Notes |
|---|---|---|
| transaction_id | yes | unique, duplicates rejected |
| source_account | yes | |
| destination_account | yes | self-transfers rejected |
| amount | yes | must be > 0 |
| timestamp | yes | parseable datetime |
| transaction_type | no | defaults to TRANSFER |
| channel | no | defaults to UNKNOWN |
| label | no | optional; real data rarely has confirmed labels. The pipeline never reads it |

Datasets:
- **Current:** our own synthetic generator (2,000 accounts, about 40,600 transactions, 57 planted mule accounts in 6 rings: 4 layering chains, 2 cycles; plus marketplace hubs and payroll bursts as legitimate hard negatives; mules also have camouflage activity). Ground truth is in a separate file so the pipeline cannot see labels.
- **Planned primary:** IBM AMLSim (https://github.com/IBM/AMLSim). It was not reachable from the build environment. To generate locally: run `python3 scripts/transaction_graph_generator.py conf.json` from the AMLSim repo, then convert the output to the canonical schema. The `ground_truth.json` format is `{account_id: {ring_id, pattern}}`.
- Secondary: PaySim (anomaly experiments only, not a mule-network dataset). Optional: BankSim, Elliptic (graph-learning benchmark only).

## 8. Graph representation

- Directed temporal graph `G(t) = (V, E(t), X(t))`. V = accounts, E = transfers `(u, v, amount, timestamp, channel)`.
- Pipeline graph: `networkx.DiGraph` aggregated per account pair (summed amount, count, first and last time). Raw transactions stay in the DataFrame (to move to PostgreSQL).
- Neo4j schema (implemented, local Docker mirror; Supabase stays record of truth): `(:Account {dataset_id, account_id, account_type, created_at, risk, sg/sb/st/sf, community, ev_depth, in_temporal_cycle})-[:TRANSFER {dataset_id, transaction_id, amount, timestamp, t, transaction_type, channel}]->(:Account)`, plus `(:Account)-[:IN_NETWORK {risk}]->(:Network {...})`. Loaded explicitly via `./run.sh neo4j-load` (CSV or Supabase ids), replace-per-dataset, and mirrored automatically after every `POST /api/analysis/run` by a background task (best-effort; the latest analysis per dataset wins).
- Planned analysis windows: 1h, 24h, 7d, 30d (not yet implemented as snapshots).

## 9. How detection works

**Chains and cycles** (`temporal/chains.py`). Edges are processed in time order. A transfer extends a chain if it leaves an account that received a transfer within the last 6 hours, and its amount is between 0.4x and 1.02x of the incoming amount (the lower bound allows splitting, upper bound allows a small tolerance). Only transfers of at least 2,000 count as chain links. Depth is capped at 6. A cycle is flagged when walking back along the chain returns to the start account after 3 or more hops. Back-and-forth between two accounts is ignored.

**Network grouping** (`risk/tamr.py`). Accounts are linked only by transfers lying on chains of 3+ hops. Accounts need their own risk in the top 8% to stay; a component needs at least one account in the top 3% and at least 3 members. Adjacency alone never adds an account. We first tried plain adjacency between high-risk accounts and it merged all six rings into one giant network, so do not revert to that.

**Pass-through** (`features/behaviour.py`). For each incoming transfer, check whether at least 80% of its amount left the account within 12 hours.

**Isolation Forest** uses log-scaled velocity, amount, counterparty, ratio, burst and degree features. Account age is deliberately excluded.

## 10. API (all under `/api`; PostgreSQL record of truth + in-memory cache)

| Endpoint | Status |
|---|---|
| POST `/data/upload` | done |
| POST `/analysis/run` | done (synchronous, about 3 s for 40k transactions) |
| GET `/analysis/status/{id}` | done |
| GET `/networks`, `/networks/{id}` | done (network detail includes accounts, edges, transaction IDs) |
| GET `/accounts/{id}`, `/accounts/{id}/neighbors` | done |
| GET `/paths` | done (observed time-ordered transfer sequences) |
| GET `/alerts` | done |
| POST/GET `/cases`, GET/PATCH `/cases/{id}` | done (cases on the `investigations` table; audited) |
| GET `/cases/{id}/report` | done (`?format=md` for markdown; built only from stored PostgreSQL evidence) |
| GET `/graph/datasets`, `/graph/alerts`, `/graph/networks[/{id}]` | done (Neo4j; take `dataset_id`) |
| GET `/graph/accounts/{id}/neighbors`, `/graph/accounts/{id}/expand` | done (Neo4j) |
| GET `/graph/paths`, `/graph/cycles` | done (Neo4j; time-ordered and gap-bounded; timeouts return 504) |
| GET `/analyses`, `/overview` | done (PostgreSQL, computed in SQL; for the Overview screen) |

Most routes take `analysis_id` as a query parameter; the `/graph/*` routes take `dataset_id`. Each account card returns risk, the four components with weighted contributions, plain-language factors, and chain and cycle evidence transaction IDs. Keep request and response schemas consistent as you add routes; move them into `backend/app/schemas/`.

## 11. Evaluation and current results

Experiments: (1) rule-based baseline, (2) Isolation Forest, (3) graph signals, (4) TAMR hybrid. Plus ablations (St only, Sf only).
Metrics: PR-AUC, precision, recall, F1, FPR at a fixed alert budget (top 3% of accounts, chosen in advance, not from labels), network recall (a ring counts as found if at least 50% of its members sit in one detected network), best-match Jaccard, network purity, pipeline latency.

Latest run (synthetic data, single seed):

| Method | PR-AUC | Precision | Recall |
|---|---|---|---|
| Rule baseline | 0.09 | 0.23 | 0.25 |
| Isolation Forest only | 0.17 | 0.00 | 0.00 |
| Graph only | 0.86 | 0.80 | 0.84 |
| TAMR hybrid | 0.97 | 0.93 | 0.98 |

Network level: 6 networks found, one per planted ring, mean Jaccard 0.75, mean purity 0.75. Full numbers are in `experiments/results.json`; always regenerate rather than copying from here.

**Read before quoting any number:**
- The data is synthetic and the generator shares assumptions with the detectors (fast forwarding, split amounts, loops).
- Chain parameters (6h window, 2,000 minimum value, 3+ hop evidence) were adjusted after looking at results on this same dataset, so the figures are optimistic. TAMR weights were not tuned.
- One seed, no confidence intervals. No chronological split yet, because the pipeline is unsupervised and labels are used only for scoring. Introduce a chronological split before adding any supervised model (XGBoost, GNN), and compute features only from information available at prediction time.
- Isolation Forest alone ranks hubs and payroll accounts as most unusual, so it caught no mules at the budget. This is an honest finding and worth showing.
- Not yet tested on a held-out generator seed, on AMLSim, or on real data.

## 12. Known issues and ideas

- Networks include some non-mule accounts (purity 0.75). Look at which legitimate accounts get pulled in and whether grouping or Sf thresholds are the cause.
- Chance chains in legitimate traffic are the main false-positive source for Sf. Hubs with many incoming transfers produce more candidate predecessors.
- Only the best predecessor per transfer is tracked, so some cycles and branching chains are missed.
- Betweenness is sampled (k=300) for speed.
- `intelligence/anomaly/` is empty; move Isolation Forest there when adding LOF or XGBoost.
- The viewer needs internet for the Cytoscape CDN and has not been visually tested.
- Run time at 40k transactions is about 3–5 s. Check scaling before using PaySim-sized data (millions of rows).

## 13. Team split and next work

| Member | Area | Suggested next tasks |
|---|---|---|
| Dev 1 | Graph algorithms | Snapshot comparison for network evolution (1h/24h/7d/30d windows); temporal motifs; reduce false chains; test on AMLSim |
| Dev 2 | ML and risk fusion | Multi-seed evaluation with confidence intervals; add LOF; chronological split; calibrate network coefficients on held-out scenarios; behavioural fingerprints over time |
| Dev 3 | Backend and data | PostgreSQL tables (accounts, transactions, account_features, network_alerts, investigations, evidence, audit_logs) ✅; Neo4j graph load ✅ (local Docker); Cypher API + dual-write ✅; cases + reports ✅; next: Alembic migrations, finish the `main.py` split (remaining routes into api/, schemas for every route), batch/async persistence (deferred) |
| Dev 4 | Frontend | Next.js + TypeScript app using real API responses only; the five screens below; Cytoscape.js network explorer; Recharts |

Frontend screens: Intelligence Overview, Network Explorer, Account Intelligence, Investigation Workspace, Model Evaluation (metrics must come from computed results).

Design: deep navy/black background, clean typography, subtle borders; cyan for normal connections, amber for suspicious indicators, red for high-priority alerts; minimal animation; no generic AI gradients.

Stretch: network evolution, behaviour fingerprinting, benchmarking dashboard, real-time ingestion, local LLM summaries of stored evidence.
Post-hackathon: bank integrations, enterprise auth, multi-tenancy, federated learning, drift monitoring, on-premise deployment. Do not build these now.

## 14. Business model (hypotheses)

B2B SaaS. Revenue: annual enterprise subscriptions, transaction-monitoring API usage, implementation and integration, premium investigation analytics, private/on-premise deployments.
Indicative pricing to test (not verified market rates): institutional pilot ₹1–3 lakh; small institution ₹5–10 lakh a year; enterprise custom.
Value: less manual investigation time, network-level visibility, prioritised alerts, better evidence traceability, fewer repetitive false positives.
Commercial deployment must consider RBI requirements, data-protection obligations, information security and institutional compliance policy.

## 15. Pitch

Opening: a bank sees a suspicious ₹50,000 transaction that looks ordinary. What if that account connects to 30 others moving millions? Transaction-level monitoring misses the network. TRACE connects transactions, finds suspicious networks, analyses behaviour and reconstructs money movement: "We don't just flag transactions. We help investigators understand the network behind them."

Seven slides: (1) TRACE, (2) Problem, (3) Solution: hybrid temporal graph intelligence, (4) Technology: graph AI + behavioural ML + risk fusion, (5) live demo and **actual** experimental results (with the synthetic-data caveat stated), (6) market and business model, (7) roadmap, impact, vision.

## 16. 24-hour sprint reference

0–2h setup, schemas, API contracts. 2–6h ingestion, graph, features, frontend skeleton. 6–10h communities, temporal patterns, Isolation Forest, fusion. 10–14h network explorer, account intelligence, path investigation. 14–18h integration, benchmarks, bug fixing. 18–21h reports, UI polish, demo scenario. 21–24h final testing, presentation, feature freeze.

## 17. Working agreements

- Branch per feature, small PRs, one reviewer from another area.
- Do not change TAMR weights or chain parameters without recording the reason and the dataset used in the Decisions log.
- After any pipeline change, rerun `python3 -m intelligence.evaluation.run` and commit the updated `experiments/results.json`.
- Add a test or evaluation check for each new detector.

## 18. Decisions log

| Date | Decision | Reason |
|---|---|---|
| 2026-12-06 | Hybrid graph + ML + behavioural approach, network-level detection | Project direction |
| 2026-12-06 | Own synthetic generator as interim dataset | AMLSim not reachable from build environment |
| 2026-12-06 | Network grouping uses only chain-evidence edges | Adjacency-based grouping merged all rings into one network |
| 2026-12-06 | Chain window 6h, min value 2,000, evidence depth 3+ | Reduced chance chains; chosen after viewing results on synthetic data, so results are optimistic |
| 2026-12-06 | Account age excluded from features | Avoid a trivially easy synthetic signal |
| 2026-12-06 | PostgreSQL 16 + SQLAlchemy (`DATABASE_URL`); dual-write with in-memory fallback | Records survive restarts without breaking the demo when the DB is down. Superseded the same day by the Supabase switch below |
| 2026-12-06 | API cache-miss reads rebuilt from PostgreSQL (`load_dataset`/`load_analysis`) | `dataset_id`/`analysis_id` keep working after an API restart (verified by clearing caches in-process); in-memory remains fallback only |
| 2026-12-06 | Switch hosted DB to **Supabase** (Session pooler `DATABASE_URL`); API keys only in git-ignored local `.env`, never in code/Git | Shared/hosted Postgres for the team and demos; engine uses the Postgres wire protocol (pooler needs `prepare_threshold=None` for psycopg3), not the Supabase REST/API keys. Data is not auto-migrated from any prior DB — populate via upload/`./run.sh test`. Verified 2026-12-06: real `DATABASE_URL` in local `.env` only, `./run.sh db-init` created the 10 tables in Supabase and `./run.sh test` persisted 40,637 transactions / 2,000 accounts+features / 6 networks / 102 evidence rows directly to Supabase |
| 2026-12-06 | **Remove the on-machine database completely** — no database service or fallback config in `.env`/code/`run.sh`/docs; Supabase is the only database | User decision: records go directly to Supabase, nothing on-machine to run or keep in sync |
| 2026-12-06 | **Neo4j as a local Docker service only** (`neo4j:5`, `docker-compose.yml`, run.sh neo4j-up / neo4j-load / neo4j-down); Supabase stays the record of truth | Graph queries without a second cloud dependency; Neo4j is a rebuildable mirror and NetworkX stays for batch analysis |
| 2026-12-06 | Neo4j loads are dataset-scoped and replace-per-dataset; analyses are mirrored by a FastAPI background task after `POST /api/analysis/run` (best-effort, failures logged) | UI uploads become queryable under `/api/graph/*` without a manual load, and a Neo4j outage never breaks upload or analysis. Trade-off: only the latest analysis per dataset is kept |
| 2026-12-06 | Graph API answers from Cypher with query timeouts (504); paths and cycles are time-ordered and gap-bounded | Stops hub-heavy queries from hanging; same "observed sequences, not fund attribution" caveat as `/api/paths` |
| 2026-12-06 | Investigation cases are network-level, stored in `investigations` (open / in_review / escalated / closed); create, update and report are written to `audit_logs`; reports use only stored PostgreSQL evidence | Traceable, restart-safe reports; no LLM and no inference beyond persisted evidence |
| 2026-12-06 | Persistence-speed work (bulk-load/batching for Supabase inserts) deferred | User decision: not a priority now. Known cost: ~2m46s per 40k-transaction upload + analysis, compute is ~3s |
| 2026-12-06 | CORS enabled for the Next.js dev origin (`CORS_ORIGINS`, default localhost:3000); `/api/overview` computed in SQL instead of restoring the analysis | Unblocks the frontend and avoids rebuilding the graph just to render the Overview screen |
| 2026-12-06 | Frontend: Next.js App Router + TypeScript, plain CSS variables (no Tailwind), Cytoscape.js + Recharts; `viewer.html` kept as a fallback | Matches the planned stack with the fewest moving parts; the viewer keeps working while screens are ported |
| 2026-12-07 | Evaluation screen reads `experiments/results*.json` read-only through the API; it never recomputes metrics and ships dataset-specific caveats | Every number on screen traces to a computed results file, and the optimism caveats travel with the numbers |
