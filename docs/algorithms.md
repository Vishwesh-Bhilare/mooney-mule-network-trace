# TRACE — Algorithms

Detailed reference for every algorithm TRACE actually uses today: what it is,
how it works in principle, and exactly how it is implemented in this codebase
(function names and parameters). Read this with `architecture.md` (system
design) and `workdone.md` (status).

> **Honest taxonomy (important).** Only **one** component is a trained ML
> model: the Isolation Forest (§7). Everything else is a graph algorithm,
> a temporal/dynamic-programming algorithm, a statistical feature, or a
> fixed-weight rule. TAMR's weights are hypotheses — they were **not**
> learned or optimised. There is no supervised classifier, no XGBoost, no
> GNN, no deep learning, and no LLM anywhere in the current code
> (`backend/requirements.txt` contains only `scikit-learn` + `networkx` as
> algorithm libraries). Planned models are listed in §18.

---

## 0. Pipeline at a glance

Orchestrated by `intelligence/pipeline.py::run(tx)`:

| # | Stage | Algorithm | Code | Output |
|---|---|---|---|---|
| 1 | Validate + normalise CSV | Rule-based validation | `ingestion/loader.py::normalise` | Clean DataFrame, sorted by time, epoch-seconds column `t` |
| 2 | Build graph | Directed multigraph→aggregated `DiGraph` | `graph/signals.py::build_graph` | Edge = account pair with summed amount, count, first/last time |
| 3 | Behavioural features | Group-by aggregates + sliding-window burst | `features/behaviour.py::account_features` | Per-account feature table |
| 4 | Temporal pass-through | Sliding-window volume forwarding (12h) | `features/behaviour.py::passthrough_features` | `fwd_frac`, `fwd_n`, `dwell_med_h` → signal `St` |
| 5 | Chains & cycles | Time-ordered edge DP (longest forwarding chain ≤6 hops) | `temporal/chains.py::find_chains`, `::chain_evidence` | Per-edge depth/predecessor, per-account longest depth, cycle set → signal `Sf` |
| 6 | Structural risk | Louvain communities + betweenness + degree + cycle membership | `graph/signals.py::structural_signals` | Signal `Sg`, community id/size |
| 7 | Behavioural anomaly | **Isolation Forest** (the only trained ML model) | `features/behaviour.py::isolation_forest_score` | Signal `Sb` |
| 8 | Normalisation | Percentile rank → 0–100 | `features/behaviour.py::pct_rank` | Comparable-centred signals |
| 9 | Fusion | TAMR fixed weighted sum | `risk/tamr.py::fuse` | Account risk `R(i)` + weighted contributions |
| 10 | Network grouping | Connected components on chain-evidence edges only | `risk/tamr.py::group_networks` | Detected networks |
| 11 | Network risk | Mean/P90/coordination weighted sum | `risk/tamr.py::network_risk` | Network risk `R(C)` |
| 12 | Explanation | Threshold rules over signals/evidence | `risk/tamr.py::explain` | Plain-language analyst factors |
| 13 | Path query (API, not scoring) | Bounded timestamp-aware DFS | `temporal/paths.py::find_paths` | Observed transfer sequences source→target |
| 14 | Evaluation only | PR-AUC, precision/recall/F1/FPR @ top-3%, network Jaccard/purity | `evaluation/run.py` | `experiments/results.json` |

Experiments E1–E4 compared in §15: rule baseline, Isolation Forest alone,
graph signal alone, full TAMR — plus two single-signal ablations.

---

## 1. Ingestion: validation and normalisation

**File:** `intelligence/ingestion/loader.py::normalise`

Not an AI/ML algorithm, but every downstream algorithm assumes its invariants.

Canonical schema — required: `transaction_id`, `source_account`,
`destination_account`, `amount`, `timestamp`. Optional with defaults:
`transaction_type="TRANSFER"`, `channel="UNKNOWN"`. `label` is kept if
present but **never read by the pipeline**.

Rules, applied in order, with rejected-row counts returned in a report
(never silently dropped):

1. Missing required column → raise `ValidationError` (whole upload rejected).
2. Coerce `timestamp` (`pd.to_datetime`, errors→NaT) and `amount`
   (`pd.to_numeric`, errors→NaN); strip whitespace from account ids.
3. Reject unparseable timestamp/amount, non-positive amount, self-transfer
   (`source == destination`), duplicate `transaction_id` (keep first).
4. Sort by `(timestamp, transaction_id)` — this total order is what the
   chain DP (§5) and path DFS (§12) rely on.
5. Add `t` = seconds since epoch (float) for fast window arithmetic.

---

## 2. Graph construction

**File:** `intelligence/graph/signals.py::build_graph`

Transactions are aggregated per ordered account pair
(`groupby([source, destination])`): summed `amount`, transfer `count`,
`first_t`, `last_t`. The result is a `networkx.DiGraph` with one edge per
account pair.

Two representations are deliberately kept side by side:

- the **aggregated graph** — for centrality/community algorithms (§8), which
  don't need individual transfer order;
- the **raw transaction DataFrame** — for the temporal DP (§5) and
  pass-through (§4), which need per-transfer timestamps and amounts.
  Aggregating first would destroy the ordering information those need.

---

## 3. Behavioural feature engineering

**File:** `intelligence/features/behaviour.py::account_features`

Per-account aggregates over the whole uploaded dataset (group-by on source
and on destination, outer-joined, missing→0):

| Feature | Definition |
|---|---|
| `in_n`, `out_n` | number of incoming / outgoing transfers |
| `in_sum`, `out_sum` | total incoming / outgoing volume (₹) |
| `in_mean`, `out_mean`, `in_std`, `out_std` | amount mean/std in each direction (std of a single transfer → 0 after fill) |
| `in_cp`, `out_cp` | unique counterparties in each direction |
| `in_vel`, `out_vel` | `in_n/days`, `out_n/days`, where `days = max(span, 1.0)` and span = (max−min timestamp)/86400 |
| `io_ratio` | `(in_n+1)/(out_n+1)` — count balance, +1 smoothing avoids div-by-0 |
| `vol_ratio` | `(in_sum+1)/(out_sum+1)` — volume balance |
| `degree` | `in_cp + out_cp` |
| `burst_1h` | max number of events (in+out) in any 1-hour window |
| `burst_share` | `burst_1h / max(in_n+out_n, 1)` |

**Burst computation:** all events touching an account are concatenated,
sorted, and a sliding window is evaluated with `np.searchsorted`:
for each event `i`, `(index of last event ≤ t_i+3600) − i`; the max is the
burst. This finds the densest 1h window starting at any event in
O(n log n) per account — no fixed clock-hour bucketing artefacts.

**Deliberate exclusion:** account age is *not* a feature (the synthetic
generator would otherwise leak an easy signal). These 13 features are
exactly the Isolation Forest input columns (§7).

---

## 4. Temporal pass-through → signal `St`

**File:** `features/behaviour.py::passthrough_features`, converted to `St`
in `pipeline.py:23`.

**Idea.** A pass-through/mule account receives money and quickly re-sends
most of it onward. For each account, for each incoming transfer
`(t0, a0)`, look at all outgoing transfers in `(t0, t0+12h]`:

```
forwarded(a0) := (sum of outgoing amounts in window) ≥ 0.8 · a0
fwd_frac      := (sum of a0 over forwarded incoming) / (total incoming)
fwd_n         := count of forwarded incoming transfers
dwell_med_h   := median time to first outgoing transfer after each incoming
```

**Implementation.** Per account: outgoing timestamps sorted, a cumulative
sum array built; each incoming transfer is answered with two
`searchsorted` calls (window bounds) + one cumsum difference — O(log n)
per incoming transfer instead of scanning all outgoing transfers.
`dwell_med_h` is computed and stored, but is **not** part of the TAMR
score; only the pass-through threshold below is.

**Conversion to `St`** (`pipeline.py`):

```
St = 100 · fwd_frac · min(fwd_n, 3)/3
```

So an account needs ≥3 forwarded incoming transfers to score its full
forwarded fraction — one lucky forward doesn't max the signal, which
reduces chance hits on ordinary accounts.

**Caveat (stated everywhere in outputs):** ≥80% re-sent within 12h is
*observed behaviour*, not attribution of the same funds. Money is fungible
and legitimate treasury/payroll accounts can also forward quickly — hence
its 0.25 weight rather than decisive use.

---

## 5. Temporal chain & cycle detection (edge DP) → signal `Sf`

**File:** `temporal/chains.py::find_chains`, `::chain_evidence`,
`::evidence_edges`. This is the single most important detection component.

### 5.1 The algorithm

A *chain* is a sequence of transfers `u0→u1→…→uk` that is time-respecting
(each hop after the previous arrived), fast, and amount-consistent. We
search for the longest such chain through every transfer with a bounded
dynamic program over time-sorted edges — essentially a longest-path DP on
the DAG of transfers ordered by time:

```
depth(e) = 1 + max depth(p)   over eligible predecessors p
```

Eligibility of predecessor `p` (into `e`'s source account) for transfer
`e = u→v` at time `t` with amount `a`:

| Condition | Parameter | Why |
|---|---|---|
| `p` arrived within the last 6h | `window_s = 6·3600` | layering forwards within hours, not days |
| `0.40 · amount(p) ≤ a ≤ 1.02 · amount(p)` | `min_ratio=0.4`, cap `1.02` | allows splitting (half-size forwards) and small fees, forbids unrelated-amount joins |
| `a ≥ 2000` | `min_amount` | only material transfers can be links — also prunes noise |
| `p` is not an immediate back-and-forth (`source(p) ≠ v`) | — | A→B→A ping-pong is not layering |
| depth capped | `max_depth = 6` | bounds search noise/depth |

**Implementation details:**

- Transactions are processed in (timestamp, id) order, once, O(N).
- `incoming[account]` is a deque of recent transfers *into* that account;
  expired entries (< 6h old) are popped from the left as time advances.
- For each transfer, at most the **60 most recent** candidate predecessors
  (`max_pred`) are examined, newest first; the predecessor with maximum
  depth wins (ties keep the most recent, because only strictly-greater
  depth replaces the incumbent). **Only the single best predecessor is
  tracked** — branching alternatives are discarded (known limitation, §17).
- Transfers below ₹2,000 are skipped entirely: they can neither extend a
  chain nor serve as predecessors (they never enter the deques).
- `depth[e] = min(6, depth[best] + 1)`; store `pred[e] = best` so any chain
  can be reconstructed by walking predecessors.

**Cycle detection** rides on the same walk: after choosing the best
predecessor of `e = u→v`, walk back along predecessor pointers; if a
transfer originating at `v` is found within the chain (≥3 hops back), `e`
closes a time-respecting cycle and is recorded in `cycle_edges`. An
account appearing in any reconstructed cycle path is *in a temporal
cycle* — a feature used by `Sg` (§8).

### 5.2 Evidence extraction

`chain_evidence` considers only chains of depth ≥ 3 (`min_hops`):

- reconstructs the full transaction-id path for each such chain;
- assigns every account on the path its longest observed depth
  (`best_depth`, used for `Sf`) and the path's evidence transaction IDs;
- assigns cycle membership + evidence similarly.

`evidence_edges` returns the set of account pairs lying on ≥3-hop chains —
this set, and only this set, is used to group networks (§10).

### 5.3 Conversion to `Sf`

```
Sf(account) = min(100, 25 · (best_depth − 1))     depth 3→50, 4→75, 5→100, 6→100
```

Accounts on no ≥3-hop chain get `Sf = 0` (via `fillna(0)` in fusion).
The mapping is a fixed monotone rescale chosen by the project, not learned.

### 5.4 Worked micro-example

Transfers (all ≥₹2,000, amounts ≈ preserved):
`A→B ₹50,000 @10:00`, `B→C ₹41,000 @11:30` (0.82× of ₹50k ✓),
`C→D ₹38,000 @12:10` (0.93× ✓), `D→E ₹30,000 @13:00` (0.79× ✓).
Depths: 1, 2, 3, 4. The last three transfers have depth ≥3, so all of
A–E get `best_depth = 4` → `Sf = 75`, with the 4 transaction IDs as
evidence. If instead `E→A` occurred within 6h of the relevant hop, the
predecessor walk from `E→A` reaches a transfer out of A within the chain
→ cycle flagged for A–E.

---

## 6. Percentile-rank normalisation

**File:** `features/behaviour.py::pct_rank`

```
pct_rank(s) = rank(s, method="average", pct=True) · 100
```

Every signal is expressed relative to the analysed population (0 = lowest,
100 = highest; ties share the average rank). This makes heterogeneous
quantities (centrality, anomaly score, forwarded fraction) commensurable
for weighted fusion. **Consequence:** scores are dataset-relative — the
same account in a different dataset can score differently; ranks are not
absolute probabilities.

---

## 7. Isolation Forest → signal `Sb` (the only trained ML model)

**File:** `features/behaviour.py::isolation_forest_score`, using
scikit-learn.

### 7.1 How Isolation Forest works

An isolation tree recursively picks a random feature and a random split
value between min/max, partitioning the data until each point is isolated
in its own leaf. Anomalous points sit in sparse regions, so they get
isolated in **few** splits (short path from root); normal points need many
splits. Averaging path lengths over an ensemble of such trees gives an
anomaly score — no labels needed, which suits AML where confirmed labels
are rare/biased.

### 7.2 TRACE implementation, exactly

```python
cols = [in_vel, out_vel, in_mean, out_mean, in_std, out_std,
        in_cp, out_cp, io_ratio, vol_ratio, burst_1h, burst_share, degree]
X = log1p(clip(features[cols], lower=0))          # compress heavy tails
X = StandardScaler().fit_transform(X)              # z-score per column
model = IsolationForest(n_estimators=300, random_state=0,
                        contamination="auto").fit(X)
Sb = pct_rank(-model.score_samples(X))             # negate: higher = odder
```

- `n_estimators=300` trees; `contamination="auto"` (no assumed fraud rate);
  fixed `random_state=0` for reproducibility.
- **Trained and scored on the same dataset** (transductive/unsupervised):
  every `POST /api/analysis/run` refits the forest on that upload's
  accounts. **No model artifact is persisted** — there is no train/test
  split and no saved pickle anywhere. Do not describe this as a
  "pre-trained model".
- Output is percentile-ranked (§6) so `Sb ∈ [0,100]` means "top x% most
  behaviourally unusual in this dataset".

### 7.3 Honest performance

Alone (experiment E2, §15) `Sb` achieves PR-AUC 0.169 and **0.000 precision**
at the top-3% budget: hubs and payroll accounts are the most *unusual*
behaviourally, so pure novelty ranking flags legitimate heavy users. This
is a real, documented finding — it is why `Sb` carries only 0.25 weight in
TAMR and why structural/temporal evidence must corroborate it.

---

## 8. Structural graph signal `Sg`

**File:** `graph/signals.py::structural_signals`

Three graph computations on the aggregated graph (§2), fused by fixed weights:

```
Sg = 45 · in_temporal_cycle
   + 30 · pct_rank(betweenness)
   + 25 · pct_rank(degree_centrality)
```

### 8.1 Louvain community detection

**Concept.** Partition nodes into communities maximising *modularity* —
density of edges inside communities vs. a null model. Louvain's greedy
two-phase method: (1) iteratively move each node to the neighbouring
community giving the largest modularity gain; (2) aggregate communities
into supernodes and repeat until modularity stops improving.

**Implementation.** NetworkX `nx.community.louvain_communities` on an
undirected copy of the graph, edge weight = transfer count (reverse edges
combined), `seed=1`. Output per account: `community` id and
`community_size`. **Note:** communities are stored/shown in the API but do
**not** enter `Sg` or network grouping directly — grouping uses chain
evidence (§10), because plain community/adjacency grouping merged all
planted rings into one giant component during development. Louvain is
available for exploration, flagged honestly rather than silently relied on.

### 8.2 Betweenness centrality (sampled)

**Concept.** `B(v) = Σ_{s≠v≠t} σ_st(v)/σ_st` — the fraction of all
shortest paths that pass through `v`. High-betweenness accounts are
bridges money routes through (mule collectors/layerers often are — but so
are legitimate hubs).

**Implementation.** Exact computation is O(V·E); TRACE uses NetworkX's
sampled approximation with `k=300` randomly chosen source nodes
(`seed=1`), dropping to `k=80` when the aggregated graph has ≥200,000
edges (`pipeline.py`), trading precision for feasibility at scale.

### 8.3 Degree centrality

NetworkX `degree_centrality` on the directed graph — normalised count of
distinct in+out neighbours. Cheap, and captures the "connected to many
accounts" mule/payroll-hub pattern.

### 8.4 Temporal-cycle membership

Binary flag from §5: account lies on a reconstructed time-respecting
cycle. Carries the largest sub-weight in `Sg` (45 points) because a fast,
amount-consistent cycle is rare in ordinary retail traffic — though
marketplace settlement loops can imitate it.

---

## 9. TAMR fusion and explanation

**File:** `risk/tamr.py::fuse`, `::explain`

### 9.1 Account risk

```
R(i) = 0.30·Sg + 0.25·Sb + 0.25·St + 0.20·Sf        (each signal ∈ [0,100])
```

`fuse` clips/fills missing signal values to [0,100]/0, computes weighted
contributions `c_Sg … c_Sf` (kept per account so the API can show *why*),
and sums to `R`. **The weights are fixed design hypotheses**
(`W = {Sg:.30, Sb:.25, St:.25, Sf:.20}`) — chosen a priori, documented as
"NOT validated weights", never fitted by regression/optimisation. The
ordering encodes a prior: structure+temporal evidence outweigh pure
behavioural novelty (validated qualitatively by E2–E4, §15).

Worked example: `Sg=80, Sb=40, St=90, Sf=75` →
`R = 24 + 10 + 22.5 + 15 = 71.5`, with contributions shown per signal.

### 9.2 Plain-language explanations

`explain` emits analyst-facing factors from transparent thresholds —
no generative text, nothing invented:

- on a temporal cycle (with transfer count);
- on a forwarding chain of depth ≥3 (with the "observed path, not fund
  attribution" caveat);
- re-sent ≥50% of incoming volume within 12h over ≥3 incoming transfers;
- `Sb ≥ 90` ("top 10% most unusual behavioural profile");
- `Sg ≥ 90` without cycle evidence ("high structural centrality — may also
  be legitimate hub behaviour").

### 9.3 Network risk

```
R(C) = 0.4·mean(R over members) + 0.4·P90(R) + 0.2·coordination
coordination = 100 · (internal transfer volume) / (all outgoing volume of members)
```

`mean` rewards overall suspiciousness, `P90` rewards having strongly
suspicious core members, `coordination` rewards money staying inside the
group (closed rings) rather than leaking out. Weights `(0.4, 0.4, 0.2)`
are likewise uncalibrated hypotheses.

---

## 10. Network grouping

**File:** `risk/tamr.py::group_networks` + `temporal/chains.py::evidence_edges`

```
1. hi = 97th percentile of R,  lo = 92nd percentile of R     (top 3% / top 8%)
2. H = undirected graph with an edge (u,v) iff:
     - (u,v) is a transfer on a ≥3-hop observed chain (evidence edge), AND
     - R(u) ≥ lo AND R(v) ≥ lo
3. networks = connected components of H with ≥3 members and ≥1 member ≥ hi
```

Design rationale: grouping by **mere adjacency** (any transfer between two
risky accounts) merged all six planted rings into one giant network in
testing. Restricting edges to actual chain-evidence transfers — plus
requiring every member's own risk in the top 8% — keeps groups tied to
observed forwarding behaviour. The ≥1-seed-at-top-3% rule prevents large
mediocre components from becoming "networks". Per project principle,
risk is never propagated to an account merely for transacting with a
risky one; membership requires its own score plus chain evidence.

---

## 11. The four TAMR signals at a glance

| Signal | Meaning | Algorithm | Code | Range / notes |
|---|---|---|---|---|
| `Sg` | Graph structural risk | §8: cycle (45) + betweenness rank (30) + degree rank (25) | `graph/signals.py::structural_signals` | 0–100; hubs score high legitimately |
| `Sb` | Behavioural anomaly | §7: Isolation Forest on 13 features | `features/behaviour.py::isolation_forest_score` | 0–100 percentile rank; refit per run |
| `St` | Temporal pass-through | §4: 12h forwarding fraction, needs 3+ forwards | `pipeline.py` (from `passthrough_features`) | 0–100; observed behaviour, not fund tracking |
| `Sf` | Forwarding-chain depth | §5: edge DP longest chain (≥3 hops) | `temporal/chains.py`, `pipeline.py` | 0 or 50/75/100 for depth 3/4/5+ |

Every signal is clipped to [0,100] (missing→0) in `risk/tamr.py::fuse`
before fusion (§9).

## 12. Bounded temporal path search (investigation aid, not scoring)

**File:** `temporal/chains.py` is scoring; this is `temporal/paths.py::find_paths`,
exposed at `GET /api/paths` (API caps `max_hops` at 6).

Depth-first search from source to target over raw transfers:

- a hop is allowed only at/after the previous hop's time and within
  `max_gap_s = 24h` of it (first hop unconstrained);
- no account repeated within a path (`seen` set); ≤ `max_hops` (default 5);
- per node only the earliest 40 outgoing transfers in-window are tried;
- stops after `max_paths = 20` results; results sorted by (hops, total hours).

Returns *observed* time-ordered sequences with transaction IDs — explicitly
labelled "not fund attribution". This is a query tool; it does not feed
any risk score.

**Cypher counterparts (Neo4j mirror, `backend/app/api/graph.py`).**
`GET /api/graph/paths` finds the same kind of sequence with a bounded
variable-length pattern `(s)-[:TRANSFER*1..k]->(t)` (k ≤ 5), keeping only paths
whose hops are time-ordered (each `t` ≥ the previous one and within
`max_gap_h`, default 24h) and that repeat no account; results are ordered by
(hops, total hours). `GET /api/graph/cycles` does the same for cycles (3–6
hops) among accounts flagged `in_temporal_cycle`, and returns one entry per
distinct account set (the fastest traversal is kept). Both are dataset-scoped, run with
query timeouts, and are investigation aids that feed no score.

---

## 13. Rule-based baseline (evaluation comparator only)

**File:** `intelligence/evaluation/run.py:59` (experiment E1).

```
flag = 1 iff in_sum > 30000 AND 0.8·in_sum < out_sum < 1.05·in_sum AND in_cp ≥ 3
```

The classic single-account AML heuristic ("large, balanced in/out, many
senders"). It is **not** used by the pipeline; it exists so E4 can be
compared against the conventional approach E1 represents.

---

## 14. Synthetic data generator (not a detection algorithm — but defines the benchmark)

**File:** `intelligence/ingestion/generator.py::generate(seed=7, ...)`

Documented here because detector behaviour can only be judged against what
was planted, and the shared assumptions are the main validity threat.

- 2,000 accounts (80% personal / 14% business / 4% marketplace / 2% payroll);
  ~36,000 background transfers, amounts log-normal, times ~13:00±4h daily
  over 30 days; 30% of background destinations are marketplace hubs.
- Payroll hard negatives: 40 salary payments in the first hour on days 0
  and 28, ₹15k–60k each.
- **Layering rings (×4):** victims → 3 collectors → 4 layer-2 → 3 layer-3 →
  2 cash-outs. Each receipt is forwarded within 40–360 minutes, split into
  2 outgoing transfers of ≈50% × U(0.9, 0.99) of the incoming amount —
  exactly the temporal/amount pattern §5 detects.
- **Cycle rings (×2):** 4–5 accounts loop funds 3 rounds, 60–300 min/hop,
  amount ×U(0.96, 0.99) per hop.
- Camouflage: every ring member also makes 10–25 ordinary transfers.
- Ground truth (57 mule accounts, ring ids) written to a *separate*
  `ground_truth.json`; detection code never opens it.

**Circularity warning (in README/docs, repeated here):** generator and
detector share assumptions (fast forwarding, split amounts, cycles), and
chain parameters (§5) were adjusted after inspecting this dataset. Reported
metrics (§15) are therefore optimistic; multi-seed/held-out evaluation is
backlog (see `whattodo.md`).

---

## 15. Evaluation methodology and results

**File:** `intelligence/evaluation/run.py`; outputs
`experiments/results.json`, `experiments/results_amlsim.json`.

**Protocol.** Labels used *only* here. Fixed alert budget chosen in
advance: flag the top 3% of accounts by score (k = round(0.03·n) = 60 of
2,000; stable descending sort). PR-AUC is threshold-free
(`sklearn.metrics.average_precision_score`); precision/recall/F1/FPR are
computed at the budget. Network metrics: a ring counts as *found* if ≥50%
of its members sit in one detected network (ring recall); best-match
Jaccard and mean purity (fraction of planted mules per detected network)
measure grouping quality. A separate diagnostic
(`evaluation/diagnose_amlsim.py`) reports per-feature ROC-AUC on AMLSim —
diagnosis only, never used for tuning-then-reporting.

**Results (synthetic v1, single seed — optimistic, see §14):**

| Method | Signal(s) | PR-AUC | Precision | Recall | F1 | FPR |
|---|---|---|---|---|---|---|
| E1 rule-based | rule (§13) | 0.085 | 0.233 | 0.246 | 0.239 | 0.0237 |
| E2 behavioural ML | `Sb` (Isolation Forest) | 0.169 | 0.000 | 0.000 | 0.000 | 0.0309 |
| E3 graph intelligence | `Sg` | 0.859 | 0.800 | 0.842 | 0.821 | 0.0062 |
| **E4 TRACE hybrid** | **TAMR `R`** | **0.972** | **0.933** | **0.982** | **0.957** | **0.0021** |
| Ablation | `St` only | 0.830 | 0.767 | 0.807 | 0.786 | 0.0072 |
| Ablation | `Sf` only | 0.731 | 0.733 | 0.772 | 0.752 | 0.0082 |

Network level: ring recall 1.00, mean best Jaccard 0.75, 6 networks
detected, mean purity 0.75. Pipeline latency ≈1.6s in the stored run
(`~3–5s` end-to-end via API). Takeaway the ablations support: no single
signal suffices; graph structure carries the most, temporal evidence
adds the rest, and Isolation Forest alone is not a detector.

---

## 16. Complexity and scaling notes

| Stage | Approx. cost | Notes |
|---|---|---|
| Features (§3) | O(N) group-bys; burst O(n log n) per account | pandas-vectorised |
| Pass-through (§4) | O(N log n) | binary search per incoming transfer |
| Chain DP (§5) | O(N · max_pred) = O(60N) worst case | single pass; deque expiry amortised O(1) |
| Isolation Forest (§7) | 300 trees over n_accounts rows | refit every run; fine at 2k accounts |
| Betweenness (§8.2) | O(k·(V+E)), k=300 (80 if E≥200k) | the main scaling bottleneck; sampled for this reason |
| Louvain (§8.1) | near-linear per pass in practice | NetworkX implementation |
| Path DFS (§12) | exponential worst case, hard-capped | ≤6 hops, ≤40 candidates/node, ≤20 paths |

Compute is ~1.6–5s at ~40k transactions. Million-row behaviour (PaySim
scale) is **untested**; note end-to-end smoke time is currently dominated
by Supabase bulk inserts (~2–3 min), not by these algorithms.

---

## 17. Limitations per algorithm

- **Isolation Forest (§7):** refit-per-dataset, no held-out validation, no
  persisted model; flags novelty, not criminality (hubs/payroll false
  positives). Dataset-relative percentile output.
- **Chain DP (§5):** tracks only the best predecessor per transfer, so
  branching chains and some cycles are missed; chance chains form easily
  through high-degree hubs (main `Sf` false-positive source); 6h/0.4×/₹2,000
  parameters were tuned on the reporting dataset.
- **Pass-through (§4):** volume-based heuristic on fungible money;
  single best-window match per incoming transfer; legitimate rapid
  forwarding (treasury, payroll) scores too.
- **Centrality (§8):** hubs legitimately maximise all of them — `Sg` alone
  has expected false positives; betweenness is sampled (approximate).
- **Louvain (§8.1):** computed and surfaced, but deliberately *not* used
  for grouping (merged rings); resolution/seed sensitivity unstudied.
- **Fusion (§9):** weights are unvalidated hypotheses; no calibration, no
  confidence intervals, single-seed evaluation, no chronological split.
- **Grouping (§10):** mean purity ≈0.75 — some legitimate accounts are
  pulled into networks via chain evidence.

---

## 18. Not used yet (roadmap — do not claim as implemented)

From `docs/whattodo.md`: Local Outlier Factor alongside Isolation Forest
(and moving anomaly models into the empty `intelligence/anomaly/` package),
supervised **XGBoost** and **GNN** experiments (both gated on first building
a chronological train/test split), multi-seed evaluation with confidence
intervals, network behaviour fingerprinting/evolution snapshots, graph algorithms running inside Neo4j (the mirror, Cypher API and
dual-write exist, but detection and scoring still run in NetworkX/pandas and
Neo4j only serves neighbour, path and cycle queries), and an
evidence-grounded local-LLM assistant (summarisation of stored evidence
only — never as a source of evidence). None of these exist in code today;
`requirements.txt` has no torch/xgboost dependencies.

---

## 19. Parameter reference (single source of truth)

| Parameter | Value | Where |
|---|---|---|
| Alert budget (evaluation) | top 3% | `evaluation/run.py` `BUDGET` |
| Chain window / min ratio / amount cap / min amount / max depth / max predecessors | 6h / 0.4 / 1.02 / ₹2,000 / 6 / 60 | `temporal/chains.py::find_chains` |
| Chain evidence minimum depth | 3 hops | `::chain_evidence`, `::evidence_edges` |
| Cycle minimum return | ≥3 hops walked back | `::find_chains` |
| `Sf` mapping | `min(100, 25·(depth−1))` | `pipeline.py` |
| Pass-through window / resend threshold | 12h / ≥80% of incoming | `features/behaviour.py::passthrough_features` |
| `St` scaling | `100·fwd_frac·min(fwd_n,3)/3` | `pipeline.py` |
| Isolation Forest | 300 trees, `contamination="auto"`, seed 0; log1p + StandardScaler on 13 features | `::isolation_forest_score` |
| Betweenness sampling | k=300 (k=80 if edges ≥200k), seed 1 | `graph/signals.py`, `pipeline.py` |
| Louvain | weighted by count, seed 1 | `graph/signals.py` |
| `Sg` sub-weights | cycle 45 / betweenness 30 / degree 25 | `graph/signals.py` |
| TAMR weights | Sg .30 / Sb .25 / St .25 / Sf .20 | `risk/tamr.py` `W` |
| Network-risk weights | mean .4 / P90 .4 / coordination .2 | `risk/tamr.py` `NET_W` |
| Grouping quantiles / min size | seed ≥97th pct, members ≥92nd pct, size ≥3 | `risk/tamr.py::group_networks` |
| Explain thresholds | depth≥3; fwd≥50% & n≥3; Sb,Sg ≥90 | `risk/tamr.py::explain` |
| Path search | ≤5 hops in function (API caps 6), 24h gap, ≤20 paths, ≤40 candidates/node | `temporal/paths.py`, `backend/app/main.py` |
| Generator | seed 7, 2,000 accounts, 30 days, 4 layering + 2 cycle rings | `ingestion/generator.py::generate` |

---

## 20. Safe vs unsafe claims (for reports/vivas)

**Safe:** "TRACE uses an unsupervised Isolation Forest for behavioural
anomaly, Louvain/betweenness/degree graph signals, a temporal DP chain &
cycle detector, pass-through features, and fixed-weight TAMR fusion —
evaluated at a fixed 3% alert budget on synthetic data (PR-AUC 0.972),
with Isolation Forest alone at 0 precision."

**Unsafe (not in the code):** "we trained XGBoost/a GNN/a neural network",
"the model was pre-trained on historical fraud", "TAMR weights were
optimised/learned", "the LLM assistant explains cases".
