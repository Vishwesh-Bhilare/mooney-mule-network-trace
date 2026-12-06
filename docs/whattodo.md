# TRACE — What To Do

Prioritised backlog from the milestone-1 state. Done work is in `workdone.md`; the design is in `architecture.md`; the source of truth is `context.md`.

Legend: **P0** = blocks the MVP demo / product story · **P1** = core product · **P2** = polish / research.

---

## P0 — Finish the MVP contract

### Backend & persistence
- [ ] Replace in-memory dicts with **PostgreSQL** persistence: `accounts`, `transactions`, `account_features`, `network_alerts`, `investigations`, `evidence`, `audit_logs`.
- [ ] Load the transaction graph into **Neo4j** (`(:Account)-[:TRANSFER]->(:Account)`) and use it for graph queries.
- [ ] `POST /api/cases` — create an investigation case from a network/alert.
- [ ] `GET /api/cases/{id}/report` — generate an investigation report from stored evidence (accounts, paths, patterns, anomaly factors, risk components).
- [ ] Split `backend/app/main.py` into `api/`, `services/`, `schemas/` (pydantic request/response models for every route).
- [ ] Background jobs for long analyses (Celery + Redis) once data outgrows the synchronous ~3 s run.

### Frontend (Next.js + TypeScript)
- [ ] Scaffold the Next.js app (`frontend/`) with the design direction: deep navy/black, clean typography, subtle borders, cyan = normal, amber = suspicious, red = high-priority, minimal animation, no generic AI gradients.
- [ ] **Intelligence Overview** screen: transactions analysed, networks detected, high-priority alerts, accounts requiring investigation, network activity charts.
- [ ] **Network Explorer**: Cytoscape.js graph, community highlighting, risk indicators, transaction edges, time filters, account expansion.
- [ ] **Account Intelligence**: transaction history, incoming/outgoing volume, behavioural analysis, connected accounts, risk breakdown.
- [ ] **Investigation Workspace**: transaction paths, evidence timeline, analyst notes, case status, report generation.
- [ ] **Model Evaluation**: precision, recall, PR-AUC, network recall, algorithm comparison (all values from computed results only).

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

- [ ] Automated tests: ingestion validation, graph signals, chain detection, TAMR fusion, API endpoints.
- [ ] CI pipeline (lint + tests + eval smoke).
- [ ] Viewer: remove CDN dependency (bundle Cytoscape locally), visual QA.
- [ ] Scale check on million-row data before PaySim-sized runs (currently ~3–5 s at 40k transactions).
- [ ] Keep datasets, credentials and sensitive records out of Git.

---

## Suggested team split (from context.md)

| Member | Area | Next tasks |
|---|---|---|
| Dev 1 | Graph algorithms | Snapshot comparison, temporal motifs, reduce false chains, AMLSim testing |
| Dev 2 | ML & risk fusion | Multi-seed eval + CIs, LOF, chronological split, coefficient calibration, fingerprints |
| Dev 3 | Backend & data | PostgreSQL, Neo4j, cases/reports, split `main.py`, background jobs |
| Dev 4 | Frontend | Next.js app, five screens, Cytoscape explorer, Recharts |

---

## Demo-critical order (recommended)

1. Frontend scaffold + Overview + Network Explorer against the real API.
2. Cases + report endpoint (so the Investigation Workspace has something to show).
3. Investigation Workspace + Model Evaluation screens.
4. Multi-seed evaluation with CIs (protects every number on the slides).
5. One differentiator demonstrably working end-to-end (evolution or fingerprinting).
