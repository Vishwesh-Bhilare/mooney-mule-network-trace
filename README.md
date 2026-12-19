# TRACE

**Financial Crime Network Intelligence Platform**  
*Follow the money. Expose the network.*

TRACE detects suspicious **money-mule networks** by analysing relationships between accounts and how money moves through them — not by scoring transactions in isolation. It reconstructs transfer paths, detects unusual account behaviour and gives investigators explainable evidence.

> **Analyst-support system.** Scores rank accounts and networks for review. They are not findings of wrongdoing, and TRACE never freezes accounts or declares anyone a criminal.

---

## Why network-level detection

A single ₹50,000 transfer looks ordinary. But if the account behind it is connected to 30 others moving millions through layered chains and cycles, transaction-level monitoring misses the bigger picture. TRACE connects transactions, discovers suspicious financial networks, analyses behaviour and reconstructs the movement of money.

Built for banks, NBFCs, payment providers, FinTechs and AML investigation teams.

---

## How it works

### TAMR — Temporal Account-Mule Risk

TRACE's hybrid intelligence framework fuses four signals, each normalised to 0–100:

| Signal | Meaning | Where computed |
|---|---|---|
| **Sg** — Graph structural risk | temporal-cycle membership, betweenness, degree | `intelligence/graph/signals.py` |
| **Sb** — Behavioural anomaly | Isolation Forest on account features | `intelligence/features/behaviour.py` |
| **St** — Temporal pass-through | share of incoming volume re-sent within 12h (needs 3+ forwarded transfers) | `intelligence/features/behaviour.py` |
| **Sf** — Transaction-flow risk | longest observed forwarding chain through the account | `intelligence/temporal/chains.py` |

Account risk:

```
R(i) = 0.30·Sg + 0.25·Sb + 0.25·St + 0.20·Sf
```

Network risk:

```
R(C) = 0.4·Mean + 0.4·P90 + 0.2·Coordination
```

Coordination = the share of a network's outgoing volume that stays inside the network.

> TAMR is a proposed system-level framework, not a published algorithm. The weights are initial hypotheses, not validated optimal values.

### Detection pipeline

1. **Ingest** a transaction CSV — validate and normalise (duplicate IDs, self-transfers, bad amounts/timestamps rejected).
2. **Build** a directed temporal account graph.
3. **Detect chains and cycles** by time-ordered edge DP (6h window, ≥2,000 minimum transfer, amount within 0.4x–1.02x of the incoming one, depth ≤ 6).
4. **Extract behaviour** — velocity, amount statistics, counterparties, in/out ratio, bursts, pass-through, degree.
5. **Score structure** — Louvain communities, sampled betweenness, degree, cycle membership.
6. **Fuse** the four signals into TAMR.
7. **Group networks** using chain evidence only (plain adjacency merged every ring into one giant network, so it is not used).
8. **Explain** every account: risk components with weighted contributions, plain-language factors, and evidence transaction IDs.

---

## Quickstart

Requires **Python 3.13+** (Node 22+ only once the Next.js UI exists).

```bash
./run.sh setup     # create .venv and install backend/requirements.txt
./run.sh data      # generate the SYNTHETIC dataset (skipped if it exists; FORCE=1 to regenerate)
./run.sh eval      # run the four experiments -> experiments/results.json
./run.sh api       # start the API + viewer on http://localhost:8000
./run.sh test      # smoke test: upload -> analyse -> assert networks detected
```

Or run everything (setup + data + eval + api):

```bash
./run.sh
```

### Manual commands

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r backend/requirements.txt

python3 -m intelligence.ingestion.generator   # SYNTHETIC data -> datasets/processed/synthetic_v1
python3 -m intelligence.evaluation.run        # metrics -> experiments/results.json
uvicorn backend.app.main:app --reload         # http://localhost:8000  (docs at /docs)
```

Port can be overridden with `PORT=9000 ./run.sh api`.

### Database — Supabase PostgreSQL (record of truth) + local Neo4j graph mirror

```bash
cp .env.example .env   # fill Supabase values; .env is git-ignored, never commit keys
./run.sh db-init       # create tables in Supabase: datasets, accounts, transactions, analyses,
                       #   account_features, network_alerts, network_members,
                       #   evidence, investigations, audit_logs
./run.sh test          # verify: [test] OK: 6 networks detected
```

Supabase setup: in the project dashboard copy **Project URL + publishable/secret
keys** (Project Settings → API) into `SUPABASE_URL` / `SUPABASE_PUBLISHABLE_KEY` /
`SUPABASE_SECRET_KEY` in `.env`, and the **Session pooler** connection string
(Dashboard → Connect) into `DATABASE_URL`
(`postgresql+psycopg://postgres.<ref>:<db-password>@aws-0-<region>.pooler.supabase.com:6543/postgres`).
The app connects to the database over the Postgres wire protocol via
`DATABASE_URL` (API keys are not used by the SQLAlchemy engine). There is no
local database — records are written directly to Supabase; inspect them in
Dashboard → Table Editor (`public` schema).

Uploads and analyses are written to PostgreSQL; on a cache miss the
API rebuilds datasets/analyses from PostgreSQL, so `dataset_id`/`analysis_id`
keep working after a restart (the in-memory cache is only a fallback when
PostgreSQL is unreachable — `GET /api/health` reports DB status). Existing
local data is **not** auto-migrated: run `./run.sh test` (or upload+analyse)
to populate Supabase, or dump/restore — see `docs/context.md` Decisions log.

**Neo4j (local Docker, graph mirror):** Supabase remains the only *record-of-truth*
database; Neo4j mirrors the account/transfer graph for graph queries (the
NetworkX pipeline is unchanged). Set `NEO4J_USER`/`NEO4J_PASSWORD` in `.env`, then:

```bash
./run.sh neo4j-up     # docker compose up -d neo4j (Browser: http://localhost:7474, Bolt: 7687)
./run.sh neo4j-load   # load synthetic_v1 + its pipeline analysis into Neo4j
                      #   or: --dataset-id <supabase-id> [--analysis-id <id>]  |  --no-analyse
./run.sh neo4j-down   # stop (named volume keeps the graph)
```

Schema is dataset-scoped — `(:Account {dataset_id, account_id, risk, sg/sb/st/sf, …})`,
`[:TRANSFER {transaction_id, amount, timestamp, t, channel}]`,
`(:Account)-[:IN_NETWORK]->(:Network {network_id, risk, …})` — and loads are
replace-per-dataset (idempotent). Verified load: 2,000 accounts, 40,637 transfers,
6 networks. `GET /api/health` reports `neo4j: available|unavailable`; the API does
not dual-write on analysis yet (load is an explicit step).

### Graph database — Neo4j (local Docker)

```bash
# .env: NEO4J_PASSWORD=...  (see .env.example; NEO4J_URI / NEO4J_USER default to bolt://localhost:7687 / neo4j)
./run.sh neo4j-up      # start Neo4j (Browser: http://localhost:7474)
./run.sh neo4j-load    # mirror a dataset/analysis into Neo4j
./run.sh neo4j-down    # stop (data volume kept)
```

Every `POST /api/analysis/run` also mirrors the graph to Neo4j in the background (best-effort; Supabase stays the record of truth), so viewer uploads are queryable under `/api/graph/*` with the returned `dataset_id`.

### Frontend (Next.js)

```bash
cd frontend
npm install
npm run dev            # http://localhost:3000 (API on :8000; set NEXT_PUBLIC_API_URL in frontend/.env.local to change)
```

Screens: Overview (`/`) and Network Explorer (`/explorer`). The original single-file viewer is still served by the API at `/`.

### Route tracker (`/tracker`) — branch `feature/fund-flow-simulation`

Every node is a bank account (not necessarily the scammer's — mules are usually third parties). Click a route on the account graph **in order**, or pick **source → destination** and let the model find the path; *Track route* then follows the funds hop-by-hop (amounts, dwell, pass-through, per-account TAMR), scores the route as a money-mule pattern, and expands **upstream** (who funded the source) and **downstream** (where the destination sent funds next) — extendable with one click. Gaps in a clicked route are bridged through observed transfers or reported missing. See [`docs/route-tracking.md`](docs/route-tracking.md).

### Fund-flow simulator (`/simulate`) — branch `feature/fund-flow-simulation`

Pick a total amount **X** (slider, ₹1,000–₹50 lakh) and how it travels — **directly** origin→destination, **layered** through intermediary accounts, **gathered** from several accounts into one collector then forwarded, **split and recombined**, or **branching out like a tree** through many intermediaries (routes are not compulsory straight lines). Set hop delay (15min–48h), per-hop retention % and repetitions; press play to animate the funds with live balances. The generated transfers are scored by the same chain (6h) and pass-through (12h) detectors as live data, producing a money-mule path prediction (0–100, Low / Needs review / High priority) with component breakdown and factors. Delays beyond 6h visibly break chain linkage — see [`docs/simulation.md`](docs/simulation.md).

### Masking line (`/masking`) — bank data stays masked

Banks cannot share transaction records, so below 5,00,000 transactions a month a bank masks its own export (account numbers and
transaction IDs become random tokens, mapping kept in an encrypted vault at the bank), TRACE analyses only the tokens, and the bank
un-masks the returned report. Details, limits and pricing: [`docs/masking-line.md`](docs/masking-line.md).

```bash
./run.sh masking-demo                 # whole round trip in the terminal, synthetic data, no database needed
./run.sh api                          # then, in the UI: Masking line -> "Use a sample bank export"
python -m masking_line mask|analyse|unmask|plans|demo     # the bank-side / TRACE-side command-line tool
```

### Demo flow

1. Start the API and open http://localhost:8000
2. Upload `datasets/processed/synthetic_v1/transactions.csv`
3. Click **Analyse**
4. Click a detected network and inspect its accounts, edges and evidence

> Note: `datasets/` is not committed. Generate the synthetic dataset with `./run.sh data` after cloning.

---

## API

All routes live under `/api`. Interactive docs: `/docs`. Most routes take `analysis_id` as a query parameter.

| Method | Endpoint | Purpose |
|---|---|---|
| POST | `/api/data/upload` | Upload a transaction CSV → `dataset_id` + validation report |
| POST | `/api/analysis/run` | Run the intelligence pipeline on a dataset |
| GET | `/api/analysis/status/{id}` | Check analysis status |
| GET | `/api/networks` | Detected networks (summary) |
| GET | `/api/networks/{id}` | Network detail: accounts, edges, transaction IDs |
| GET | `/api/accounts/{id}` | Account intelligence: risk, components, factors, evidence |
| GET | `/api/accounts/{id}/neighbors` | Connected accounts |
| GET | `/api/accounts/{id}/transactions` | Account transaction history (newest first) + in/out totals |
| POST | `/api/admin/login` (+ `GET /api/admin/me`) | Optional admin login (env `ADMIN_USERNAME`/`ADMIN_PASSWORD`; **no default password** — unset = login disabled) |
| POST | `/api/admin/accounts/{id}/hold|release|report-risk`, `/api/admin/transactions/{id}/hold` | Admin-only TRACE-internal hold/report flags (audit-logged; never stops real bank transfers) |
| GET | `/api/admin/controls` | Current admin control status per account in an analysis |
| GET | `/api/admin/queue` | Admin-only queue: flagged (likely mule) networks only, never the full graph |
| POST | `/api/admin/networks/{id}/hold|release` | Hold/stop (or release) a whole flagged network in TRACE |
| POST | `/api/admin/networks/{id}/attention-report` | Generate a draft cyber-crime complaint: self-attention transformer over the network's accounts and the TAMR model prediction |
| POST | `/api/admin/complaints/{id}/verify|file` | Admin cross-verification (full checklist required), then filing to Cyber Crime (reference recorded; accounts marked `complaint_filed`) |
| GET | `/api/admin/complaints[/{id}]` (+`?format=md`) | List/get complaints and the downloadable complaint pack |
| GET | `/api/paths` | Bounded time-ordered transfer paths (≤6 hops) |
| GET | `/api/alerts` | Ranked alerts |
| GET | `/api/graph/*` | Neo4j-backed graph queries (`dataset_id`): alerts, networks, neighbours, expand, paths, cycles |
| GET/POST | `/api/simulate[/modes]` | Fund-flow simulation: path modes + score a simulated transfer path (stateless, nothing persisted) |
| GET/POST | `/api/route/graph`, `/api/route/track` | Route tracker: selectable account graph + track a clicked source→…→destination route (hops, TAMR, upstream/downstream, mule-route prediction) |
| GET | `/api/analyses`, `/api/overview` | List analyses; Overview stats (counts, risk histogram, daily activity, top networks) |
| GET | `/api/evaluation[/{name}]` | Model evaluation results from `experiments/results*.json` (read-only) |
| POST/GET/PATCH | `/api/cases[/{id}]` | Create, list, update investigation cases |
| GET | `/api/cases/{id}/report` | Evidence report (JSON, or `?format=md`) |

### Canonical transaction schema

| Column | Required | Notes |
|---|---|---|
| `transaction_id` | yes | unique; duplicates rejected |
| `source_account` | yes | |
| `destination_account` | yes | self-transfers rejected |
| `amount` | yes | must be > 0 |
| `timestamp` | yes | parseable datetime |
| `transaction_type` | no | defaults to `TRANSFER` |
| `channel` | no | defaults to `UNKNOWN` |
| `label` | no | optional; the pipeline never reads it |

---

## Results

Evaluated on **SYNTHETIC** data (2,000 accounts, ~40,600 transactions, 57 planted mule accounts in 6 rings, plus marketplace hubs and payroll bursts as legitimate hard negatives). Alert budget: top 3% of accounts by score, fixed in advance.

| Method | PR-AUC | Precision | Recall | F1 | FPR |
|---|---|---|---|---|---|
| E1 rule-based baseline | 0.085 | 0.233 | 0.246 | 0.239 | 0.0237 |
| E2 behavioural ML (Isolation Forest, Sb) | 0.169 | 0.000 | 0.000 | 0.000 | 0.0309 |
| E3 graph intelligence (Sg) | 0.859 | 0.800 | 0.842 | 0.821 | 0.0062 |
| **E4 TRACE hybrid (TAMR)** | **0.967** | **0.933** | **0.982** | **0.957** | 0.0021 |
| ablation: temporal pass-through only (St) | 0.798 | 0.717 | 0.754 | 0.735 | 0.0087 |
| ablation: chain only (Sf) | 0.731 | 0.733 | 0.772 | 0.752 | 0.0082 |

Network level: ring recall (≥50% of a ring inside one detected network) = **1.00**, mean best Jaccard = **0.75**, networks detected = **6**, mean purity = **0.75**.

Full numbers are in `experiments/results.json` (AMLSim run: `experiments/results_amlsim.json`; AMLSim chain-link investigation: `docs/amlsim-tuning.md`). Multi-seed check on four fresh generator seeds (11/42/101/2026, pipeline not tuned on them): TAMR PR-AUC **0.982 ± 0.009**, precision@3% 0.933 on every seed, network recall 1.00 on every seed (`experiments/results_multiseed.json`).

### Read before quoting any number

- The data is generated by `intelligence/ingestion/generator.py` — **synthetic**, not real bank data, and not IBM AMLSim (AMLSim was not reachable from the build environment; an adapter exists in `intelligence/ingestion/amlsim_adapter.py`).
- The detectors and the generator share assumptions (fast forwarding, split amounts, cycles). Chain parameters (6h window, ≥2,000 minimum value, 3+ hop evidence) were adjusted after inspecting results on this same dataset, so the figures are **optimistic**. TAMR weights were not tuned.
- Isolation Forest alone ranks hubs and payroll accounts as most unusual, hence 0 precision at the alert budget.
- Headline seed-7 figures are backed by a 4-seed spread (above), but there is still no chronological train/test split (the pipeline is unsupervised; labels are used only for evaluation), and the generator's patterns share assumptions with the detectors.
- Observed transfer paths are **not** attribution of specific funds. Money is fungible.
- Graph patterns (hubs, cycles) are not proof of crime. Marketplaces and payroll look similar.

---

## Repository layout

```
.
├── backend/                 FastAPI app + requirements
│   └── app/                 main.py, api/ (graph, cases), core/, models/, schemas/, services/
├── intelligence/            all detection logic (importable package)
│   ├── ingestion/           loader.py, generator.py, amlsim_adapter.py
│   ├── graph/               signals.py
│   ├── temporal/            chains.py, paths.py
│   ├── features/            behaviour.py
│   ├── anomaly/             (placeholder)
│   ├── risk/                tamr.py
│   ├── evaluation/          run.py, diagnose_amlsim.py
│   └── pipeline.py          end-to-end orchestration
├── frontend/viewer.html     minimal Cytoscape viewer
├── datasets/                NOT committed (see .gitignore)
├── experiments/             results.json, results_amlsim.json
├── docs/                    architecture, context, workdone, whattodo, run.sh
├── docker-compose.yml       local Neo4j service only (Supabase stays hosted)
├── run.sh                   all | setup | data | eval | api | test | db-init | neo4j-up | neo4j-load | neo4j-down | db-init | neo4j-up/load/down
└── README.md
```

---

## Documentation

| Doc | Contents |
|---|---|
| [`docs/architecture.md`](docs/architecture.md) | System design, data model, pipeline, API, decisions |
| [`docs/algorithms.md`](docs/algorithms.md) | Every algorithm in detail: theory, exact implementation, parameters, limitations |
| [`docs/context.md`](docs/context.md) | Team handoff: product direction, rules, decisions log |
| [`docs/masking-line.md`](docs/masking-line.md) | Masking line, two-mode business model, pricing, limits |
| [`docs/workdone.md`](docs/workdone.md) | Completed milestones |
| [`docs/whattodo.md`](docs/whattodo.md) | Prioritised backlog |

---

## Status & roadmap

Milestone 1 is complete end to end: upload → validate → graph → chains/cycles → signals → TAMR → network grouping → API → viewer.

Next up (see [`docs/whattodo.md`](docs/whattodo.md)):

- PostgreSQL persistence ✅, Neo4j graph mirror + Cypher API + dual-write ✅, investigation cases + reports ✅ — next: Alembic migrations, Next.js UI
- Full Next.js investigation UI (overview, network explorer, account intelligence, workspace, model evaluation)
- Network behaviour fingerprinting and network evolution detection
- Evidence-first AI investigation assistant (local LLM summarising stored evidence only)
- Chronological train/test split (multi-seed evaluation done: see above)
- XGBoost / GNN experiments, automated tests and CI

---

## Limits of the MVP

- Neo4j keeps only the latest analysis per dataset (each upload is a new dataset there); cases are network-level only.
- Without PostgreSQL the app falls back to purely in-memory storage (analyses do not survive a restart in that mode); with PostgreSQL, datasets/analyses are restored from the DB on demand.
- The viewer needs internet for the Cytoscape CDN and has not been visually tested.
- Runtime is ~3–5 s for 40k transactions; scaling to PaySim-sized data (millions of rows) is untested.
- Tested on held-out generator seeds (above) and benchmarked on one AMLSim run (`docs/amlsim-tuning.md` — network recovery is weak there for documented reasons); not yet tested on real bank data.
