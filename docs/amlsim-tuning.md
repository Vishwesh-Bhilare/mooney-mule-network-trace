# Why AMLSim fails — chain-link counts and tighter linking rules

Reproduction: `python -m intelligence.evaluation.amlsim_tuning`
(full grid in `experiments/results_amlsim_tuning.json`). Rings (391 fraud
alerts) are split alternately within each pattern into 196 TUNE / 195 TEST
rings; the linking rule is selected on TUNE only and reported on TEST.
Dataset: `datasets/processed/amlsim_v1` — 1,323,034 transactions, 9,999
accounts, day-resolution timestamps (1 step = 24h assumed), 1,639 ring
accounts in 391 rings (199 fan_in + 192 cycle).

## The backlog hypothesis, tested

> *"48h window + no minimum amount on day-level timestamps, so unrelated
> transfers link into chains and merge into one network."*

**Link counts confirm the merging half.** The original rule
(48h, min_amount=0, ratio≥0.4) produced **292,425 linked hops** and
**89,746 deep-chain hops** (depth≥3): at ~6,600 transactions/day over
10k accounts, ordinary traffic chains into everything. The detected
"network" was a single 623-account component (purity 0.25 on TEST rings).

Tighter rules collapse the spurious linking:

| Rule | Linked hops | Deep hops | Networks (TEST) | Largest | TEST recall@50% | TEST Jaccard |
|---|---:|---:|---:|---:|---:|---:|
| base: 48h, min 0, ratio 0.4 | 292,425 | 89,746 | 1 | 623 | 0.077 | 0.0018 |
| 0h (same-step), min 0, ratio 0.4 | 88,553 | 5,382 | 6 | 354 | 0.021 | 0.0054 |
| 24h, min 440, ratio 0.4 | 20,238 | 504 | 1 | 3 | 0.000 | 0.0000 |
| 72h, min 0, ratio 0.9 | 128,710 | 17,178 | 9 | 353 | 0.036 | 0.0172 |
| **72h, min 0, ratio 0.95** | **80,999** | **7,387** | **15** | **155** | 0.046 | **0.0391** |
| **96h, min 0, ratio 0.9 (selected on TUNE)** | 158,807 | 31,753 | 6 | 472 | **0.077** | 0.0081 |

Selected on TUNE (recall, then Jaccard): **96h, min_amount=0, ratio≥0.9** —
TEST recall 0.077 (same as base), TEST Jaccard 0.0081 (4.5× base), purity
0.25→0.32. The best-Jaccard rule (72h, ratio≥0.95) gives TEST Jaccard
0.039 (22× base) at recall 0.046.

## Why tighter linking alone does not fix AMLSim

1. **Absolute `min_amount` excludes the fraud itself.** AMLSim fraud
   transfers are tiny: median **10.6**, p95 ≈ 19, max ≈ 20 — against a
   normal-transaction median of 157. Any `min_amount` ≥ ~150 (normal
   median/p75) deletes every fraud hop: recall goes to exactly 0.000.
   Linking for this data must be *relative* (amount ratio), not absolute.
   (The synthetic generator plants 9k–90k hops, so the synthetic default
   `min_amount=2000` is correct there — linking rules are per-dataset.)
2. **Cycle hops carry identical amounts.** 100% of AMLSim cycles have
   `amt_cv = 0` (every hop the same amount), spread over a median of 4
   distinct steps / 8-step span. Amount-equality rules (ratio ≥0.9–0.95,
   window ≥72h) are what un-merge the giant component; TEST cycle recall
   rises 0.074 → 0.137 (96h rule) / 0.095 (72h r0.95 rule).
3. **Fan-in rings have no chain to link.** Half the rings are fan-in:
   4 senders → 1 receiver, 4 transactions, and the collector does not
   forward. TEST fan-in recall is ≤0.08 under *every* rule (0.00–0.02 for
   the equality rules). Chain-evidence grouping structurally cannot
   recover convergence patterns; that needs many-to-one grouping
   (in-degree concentration, `in_cp` AUC 0.715 is the strongest
   fan-in-ish signal in `diagnose_amlsim`).
4. **The grouping risk gate excludes ring accounts.** `group_networks`
   keeps only accounts ≥92nd percentile of TAMR `R` with a ≥97th-percentile
   seed. Each ring account has ~5 fraud transactions among ~150 ordinary
   ones (median), so its TAMR score is diluted (account-level PR-AUC:
   TAMR 0.29 vs graph-only Sg 0.34 in `results_amlsim.json`). Even a
   perfectly linked ring usually has no member above the seed threshold.

## Decisions

- **Do not change the pipeline's default chain params** (6h, min_amount=2000,
  ratio 0.4): they match the hour-resolution synthetic data (planted hops
  halve each layer, ratio ≈0.45–0.5 — a ratio≥0.9 rule would break them).
  Linking rules must be chosen per dataset from its timestamp resolution
  and amount scale; `amlsim_tuning.py` is the harness for that.
- For AMLSim-like day-resolution data, **amount-equality linking**
  (window 72–96h = 3–4 steps, ratio ≥0.9, min_amount=0) is strictly better
  than the original 48h/0.4 rule (Jaccard ×4.5–22 on held-out rings) —
  but it is not a fix on its own.
- Real AMLSim recovery additionally needs (next steps, not done here):
  convergence (fan-in) grouping, and grouping gates that don't require a
  top-3% TAMR seed for equal-amount cycle evidence.
