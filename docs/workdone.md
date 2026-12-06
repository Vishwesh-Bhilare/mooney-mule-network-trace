# TRACE — Work Done

Status: **Milestone 1 complete** (end-to-end MVP pipeline working). Last updated: 2026-12-06.

The full story is in `context.md`; the system design is in `architecture.md`; what remains is in `whattodo.md`.

---

## 1. Project foundation

- [x] Project direction finalised: hybrid Graph Analytics + Machine Learning + Behavioural Analysis.
- [x] Detection scope finalised: whole suspicious networks, not single accounts.
- [x] Product framing: analyst-support B2B enterprise platform (never freezes accounts or declares criminality).
- [x] Repository structure (`backend/`, `intelligence/`, `frontend/`, `datasets/`, `experiments/`, `docs/`).
- [x] `context.md` handoff document and `README.md` with run instructions, results and limitations.
- [x] `run.sh` runner: `all | setup | data | eval | api | test`.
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

- [x] FastAPI app with in-memory storage (`backend/app/main.py`):
  - `POST /api/data/upload`
  - `POST /api/analysis/run`
  - `GET /api/analysis/status/{id}`
  - `GET /api/networks`, `GET /api/networks/{id}` (accounts, edges, transaction IDs, caveat)
  - `GET /api/accounts/{id}`, `GET /api/accounts/{id}/neighbors`
  - `GET /api/paths` (observed sequences, explicitly not fund attribution)
  - `GET /api/alerts`
  - `GET /` → viewer
- [x] Minimal Cytoscape network viewer (`frontend/viewer.html`): upload CSV → Analyse → click a network.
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

---

## What is explicitly NOT done yet

See `whattodo.md`. Highlights: PostgreSQL/Neo4j persistence, cases/report endpoints, Next.js UI, network evolution, behaviour fingerprinting, LLM investigation assistant, tests/CI, multi-seed evaluation, XGBoost/GNN experiments.
