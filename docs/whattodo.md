# TRACE — What To Do

Prioritised backlog from the milestone-1 + PostgreSQL + Neo4j + cases + Next.js screens state, updated 2026-12-08 (incl. the §15–§18 batch in `workdone.md`, committed as `7aace3b`, and the same-day UI batch: Model Evaluation screen removed, Admin queue link hidden when logged out, Business model pitch page added, second synthetic dataset `synthetic_v2` generated locally). Done work is in `workdone.md`; the design is in `architecture.md`; the source of truth is `context.md`.

Legend: **P0** = blocks the MVP demo / product story · **P1** = core product · **P2** = polish / research.

---

## P0 — Finish the MVP contract

### Backend & persistence
- [x] **PostgreSQL** persistence done (Supabase hosted Postgres via Session-pooler `DATABASE_URL` in local `.env` — the only database, no local Postgres; SQLAlchemy schema for `accounts`, `transactions`, `account_features`, `network_alerts`, `investigations`, `evidence`, `audit_logs` + `datasets`/`analyses`/`network_members`/`account_controls`/`cyber_complaints` (12 tables total); uploads/analyses written via `DATABASE_URL`, API cache-miss reads rebuilt from PostgreSQL so ids survive restarts; in-memory fallback retained when the DB is down).
- [x] **Neo4j graph load done** (deployment decided: **local Docker service for Neo4j only** — `docker-compose.yml`, `./run.sh neo4j-up|neo4j-load|neo4j-down`; Supabase stays the record of truth). Dataset-scoped schema `(:Account)-[:TRANSFER{transaction_id, amount, timestamp, t, channel}]->(:Account)` + `(:Account)-[:IN_NETWORK]->(:Network)` with TAMR risk props; explicit replace-per-dataset load from CSV or Supabase (`backend/app/core/load_neo4j.py`, `services/graph_persistence.py`); verified synthetic load 2,000 accounts / 40,637 transfers / 6 networks. NetworkX kept for batch/algorithm work. **API graph queries + analysis dual-write done** (`/api/graph/*`, background mirror after `/api/analysis/run`, viewer expand/trace). **Next:** keep per-analysis history in Neo4j (loader replaces per dataset), prune stale datasets (cycle dedupe in `/api/graph/cycles` since done — see below).
- [x] **Frontend-ready API:** CORS for the Next.js dev origin, `GET /api/analyses`, `GET /api/overview` (Overview screen data), `/api/graph/cycles` deduplicated.
- [ ] Replace `create_all` schema creation with **Alembic migrations** before the schema changes further (initial migration = current 12-table schema in `backend/app/models/tables.py`, incl. `account_controls` and `cyber_complaints`).
- [x] **Commit the 2026-12-08 working-tree batch** (done, `7aace3b`): admin queue/complaints + attention report + no-default-password hardening, fund-flow simulator, route tracker, detection fixes (3-account cycles, FIFO pass-through) + re-run `experiments/results.json`, multi-seed + AMLSim-tuning results/scripts, money-trail replay, timestamp/case-report fixes, README/new docs (`admin-complaints.md`, `simulation.md`, `route-tracking.md`, `amlsim-tuning.md`).
- [x] `POST /api/cases` — create an investigation case from a network (+ list/get/PATCH status & notes). Account-level cases still open.
- [x] `GET /api/cases/{id}/report` (JSON or `?format=md`) — generated an investigation report from stored evidence (accounts, paths, patterns, anomaly factors, risk components).
- [~] Split `backend/app/main.py`: partially done — `core/database.py`, `core/security.py`, `models/tables.py`, `services/{persistence,cases,admin_controls,complaints,graph_persistence}.py`, `api/{graph,cases,overview,accounts,admin,evaluation,simulation}.py` and `schemas/{cases,admin}.py` extracted (the route tracker endpoints added 2026-12-08 went into `main.py` next to the other analysis-scoped routes). Remaining in `main.py`: health, upload, analysis run/status, networks, account card + neighbours, paths, alerts, `/api/route/graph|track`, viewer `/` — move these into `api/` with pydantic request/response models in `schemas/`.
- [ ] Background jobs for long analyses (Celery + Redis): pipeline compute is ~3 s at 40k transactions, but end-to-end `./run.sh test` against Supabase took ~2m46s (cloud bulk inserts via the pooler), so persistence — not compute — is the current bottleneck to async-ify/batch. **Deferred by decision (2026-12-06):** not being worked on for now; first step when revisited is bulk-loading (COPY) instead of batched INSERTs.

### Frontend (Next.js + TypeScript)
- [x] Scaffold the Next.js app (`frontend/`) with the design direction: deep navy/black, clean typography, subtle borders, cyan = normal, amber = suspicious, red = high-priority, minimal animation, no generic AI gradients.
- [x] **Intelligence Overview** screen: transactions analysed, networks detected, high-priority alerts, accounts requiring investigation, network activity charts.
- [~] **Network Explorer**: done: Cytoscape graph, risk colours, transfer edges, account expansion (Neo4j), path tracing (Neo4j), community colouring, open case. Remaining: time filters (needs per-edge timestamps in `/api/networks/{id}`).
- [x] **Account Intelligence**: `/accounts` (lookup + top alerts) and `/accounts/[accountId]` (risk breakdown, factors, chain/cycle evidence, volume totals, transaction history via `GET /api/accounts/{id}/transactions`). Connected accounts remain in the Explorer's expand/graph views.
- [x] **Investigation Workspace**: `/investigations` (case list + status filter) and `/investigations/[caseId]` (status/notes editing, network summary, accounts, internal edges, chain/cycle evidence, timeline, report JSON/.md downloads).
- [x] **Admin login + TRACE-internal controls**: optional (never required to browse); top-right “Admin login” in the header, env-configured user (`ADMIN_USERNAME`/`ADMIN_PASSWORD`, **no default password** — unset disables admin login), HMAC bearer tokens. Admins can hold/release/report-as-risk an account or hold a specific transaction (`/api/admin/*`, `account_controls` table + audit log). These are recorded flags inside TRACE only — TRACE never stops/freezes real bank transfers (analyst-support rule).
- [x] **Admin flagged-network queue + cyber-crime complaint workflow**: `/admin` shows admins only the model's flagged networks (`GET /api/admin/queue`, never the full graph); admins can hold/release a whole network, generate a complaint report with a NumPy multi-head self-attention transformer over the accounts' TAMR features (`intelligence/attention_report.py`, deterministic/untrained), cross-verify it against a required checklist + notes, then file it (`cyber_complaints` table; filing records the `CC-…` reference, marks accounts `complaint_filed`, and yields a downloadable complaint pack for the portal/bank nodal cell — real-world action stays with the bank/cyber cell). See `docs/admin-complaints.md`. **Sidebar update (2026-12-08):** the "Admin queue" nav link is hidden when logged out (shown only to a logged-in admin); the `/admin` page itself remains gated to the login prompt with no queue data for anonymous visitors.
- [x] **Model Evaluation (removed from UI 2026-12-08)**: the `/evaluation` page and its sidebar link were deleted (`/evaluation` now 404s); the read-only backend endpoints `GET /api/evaluation[/{name}]` over `experiments/results*.json` remain in `backend/app/api/evaluation.py`, and re-running `./run.sh eval` still regenerates the results files. (Multi-seed mean±std data exists — see P1.)
- [x] **Route tracker**: `/tracker` — click accounts in order (or source → destination) on the account graph of the current analysis; hop-by-hop TAMR/pass-through/dwell, money-mule route prediction, upstream/downstream expansion with one-click extend (`GET /api/route/graph`, `POST /api/route/track`, `intelligence/route_tracking.py`). Gaps bridged via observed transfers or reported missing. See `docs/route-tracking.md`.
- [x] **Fund-flow simulator**: `/simulate` — move amount X (₹1,000–₹50 lakh) directly, layered, gathered (fan-in), split-and-recombined, or branching like a tree through intermediaries; delay (15min–48h+), retention % and repeats are the teaching knobs; Play animation with live balances; scored by the same 6h-chain/12h-pass-through detectors as live data (`GET /api/simulate/modes`, `POST /api/simulate`, `intelligence/simulation/simulator.py`; stateless, nothing persisted). See `docs/simulation.md`.
- [x] **Demo verified end-to-end on a clean clone** (`step1/demo-verification` fixes cherry-picked in: case-report internal date range, naive-timestamp formatting, layered-map cycle edges): fresh clone + generated synthetic data + configured `.env` → upload (40,637 rows) → analyse (6 networks) → Explorer detail → open case → report JSON/Markdown all pass; frontend pages serve 200. Without a configured `DATABASE_URL` cases correctly 503 (PostgreSQL is required for cases).
- [x] **Money-trail replay**: Play/Pause + time slider + running total moved in the Explorer Money trail (faded = later transfers). Labelled a replay of observed transfers — not a simulation or fund tracing. No backend change.
- [x] **Detection fixes**: 3-account cycles now flagged (`chains.py` walk-back threshold hops≥2; xfail removed); pass-through no longer double-counts (outgoing volume allocated FIFO and consumed once in `passthrough_features`). Synthetic evaluation re-run after both: TAMR PR-AUC 0.9717→0.9673, St ablation 0.830→0.798, network metrics unchanged.
- [x] **Business model pitch page** (`/business`, added 2026-12-08): static, judge-facing page from `context.md` §14 — who pays (banks/NBFCs/payment companies/FinTechs + AML teams) and why, the five revenue streams (annual subscriptions, API usage, implementation/integration, premium investigation analytics, private/on-premise), indicative pricing tiers (Pilot ₹1–3 lakh · Growth ₹5–10 lakh/yr · Enterprise custom), value points, and a GTM roadmap with "In product today" vs "Roadmap" badges. **Pitch material only: no payment gateway, subscriptions, tenancy or billing logic is implemented** (deferred post-hackathon per `context.md` §14/§13); pricing is labelled indicative/unvalidated and demo data synthetic.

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

- [x] **Multi-seed evaluation** (`intelligence/evaluation/multi_seed.py` → `experiments/results_multiseed.json`): seeds 11/42/101/2026 (pipeline not tuned on them) — TAMR PR-AUC **0.9824 ± 0.0088** [0.9707..0.9915], P@3% 0.9333 ± 0, F1 0.9573 ± 0.0058, network recall@50% 1.0 on all seeds, mean Jaccard 0.709 ± 0.055. The default-seed (7) headline is not a fluke.
- [ ] **Present multi-seed results on the Evaluation screen**: `results_multiseed.json` (different shape from the single-run files) should render as mean ± std / range per method, not as a single-run table; likewise decide how `results_amlsim_tuning.json` should appear (or stay file-only).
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

- [x] **Second synthetic dataset `datasets/processed/synthetic_v2/`** (generated 2026-12-08, seed 2027; gitignored like `synthetic_v1` per the keep-datasets-out-of-Git rule): 39,880 transactions / 2,000 accounts / 56 planted mules in 6 rings, with `transactions.csv` + `accounts.csv` + `ground_truth.json` (evaluation only) + `summary.json` labelling it synthetic. Loader-clean (0 rejected rows); pipeline sanity run detects 6 networks.
- [ ] Make **IBM AMLSim** the primary dataset (already have adapter + a processed copy; document generation config and benchmark on it). Chain-link investigation done (`docs/amlsim-tuning.md`, `amlsim_tuning.py`): the 48h/min-0 rule links 292k hops and merges rings into one 623-account network; amount-equality rules (72–96h, ratio ≥0.9, min_amount=0) cut deep hops 89.7k→7.4k and raise held-out Jaccard ×4.5–22, but recall stays ≤0.077 because fraud amounts (~10–20) are excluded by any absolute min_amount, fan-in rings have no chain to link, and the TAMR-quantile grouping gate excludes diluted ring accounts. Still needed: fan-in/convergence grouping + seed-gate rework.
- [ ] **Fan-in / convergence grouping for AMLSim-like data**: many-to-one patterns (in-degree concentration; `in_cp` AUC 0.715 in `diagnose_amlsim`) that chain-evidence grouping structurally cannot recover — fan-in recall is ≤0.08 under every linking rule (see `docs/amlsim-tuning.md`).
- [ ] **Grouping seed-gate rework**: `group_networks` requires a top-3% TAMR seed and ≥92nd-percentile members, which excludes diluted ring accounts on AMLSim (~5 fraud txns among ~150 ordinary ones per account); per-dataset linking/grouping params harness is `intelligence/evaluation/amlsim_tuning.py` (defaults unchanged by decision: 6h/min-2,000/ratio-0.4 match the synthetic data).
- [ ] Integrate **PaySim** for transaction-level anomaly experiments (not a mule-network dataset).
- [ ] Optional: BankSim, Elliptic (graph-learning benchmark only).
- [ ] Add **Local Outlier Factor** alongside Isolation Forest.
- [ ] Move Isolation Forest into `intelligence/anomaly/` (currently empty) and add further models there.
- [ ] **XGBoost** experiment (supervised, only after the chronological split exists).
- [ ] **Graph Neural Network** experiment (PyTorch Geometric), e.g. node classification on the transaction graph.

---

## P2 — Engineering quality

- [~] Automated tests: **210 passed** (`pytest tests -q`, 2026-12-08). Unit: ingestion/loader, generator, graph signals, chains/paths, behaviour (incl. FIFO pass-through regression), TAMR, pipeline, evaluation, AMLSim adapter, attention report, route tracking, simulation. API (SQLite): admin login/controls (incl. no-default-password regression), admin complaints workflow, account transactions, evaluation, review-queue data, cases report, route tracking, simulation. Still open: `/api/graph/*` (needs a Neo4j fixture), remaining endpoints (upload/analysis/networks/paths/alerts lifecycle in `main.py`).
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
| Dev 1 | Graph algorithms | Snapshot comparison, temporal motifs, reduce false chains, AMLSim fan-in/convergence grouping + seed-gate rework |
| Dev 2 | ML & risk fusion | Multi-seed eval + CIs ✅ done; next: LOF, chronological split, coefficient calibration, fingerprints, present multi-seed intervals on `/evaluation` |
| Dev 3 | Backend & data | PostgreSQL ✅ done; Neo4j load ✅ done; Cases/reports ✅ done; admin complaints/simulator/route-tracker APIs ✅ (working tree — commit first); next: Alembic, finish split of `main.py`, background jobs (deferred) |
| Dev 4 | Frontend | Next.js app + all screens ✅ done (incl. `/admin`, `/simulate`, `/tracker`); next: Explorer time filters, Evaluation multi-seed presentation, visual QA / remove viewer CDN dependency |

---

## Demo-critical order (recommended)

1. Commit the 2026-12-08 working-tree batch so the documented features (admin complaints, simulator, route tracker) are in git history; then chronological split + AMLSim fan-in grouping / seed-gate rework (protects the numbers on real-ish data, not just synthetic).
2. One differentiator demonstrably working end-to-end (evolution or fingerprinting) — route-tracker upstream/downstream expansion exists, but graph snapshots / fingerprinting over time are not built yet.
3. Hardening: Alembic migrations, finish the `main.py` split, tests/CI, persistence speed (deferred), Explorer time filters, present multi-seed intervals on `/evaluation`.

---

## Masking line / two-mode business model (added 2026-12-19)

- [x] Masked-report mode: masking line, TRACE-side analysis, bank-side un-masking (`docs/masking-line.md`).
- [ ] Make Sg (betweenness sampling) and Sb (Isolation Forest) independent of account label order, so masked and raw runs agree exactly.
- [ ] Support multi-slice jobs with one vault (consistent tokens across weekly slices of one month).
- [ ] Package the masking tool as a standalone bank-side download (it needs only pandas + cryptography).
- [ ] Mode 1: API keys, per-analyst seats, metering against the 500,000 tx/month threshold.
- [ ] Legal / RBI / data-protection review of the pseudonymisation approach before any real deployment.
- [ ] Verify "Open in the review queue" against the real Supabase database on a 40k-row masked job (persistence is slow; the page polls).
