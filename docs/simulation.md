# Fund-flow simulation (`/simulate`)

Branch: `feature/fund-flow-simulation`.

Move a total amount **X** from an origin account to a destination and let TRACE's
graph intelligence predict whether the *path* looks like an attempt to build a
money-mule route. Four ways to travel:

| Mode | Path | What graph intelligence sees |
|---|---|---|
| `direct` | `SRC -> DEST` | One hop. No intermediary, no pass-through, no chain — amount alone scores almost nothing. |
| `layered` | `SRC -> MID -> … -> DEST` | A forwarding chain if each hop lands within 6h at 0.4×–1.02× the previous amount; pass-through if re-sent within 12h. |
| `fan_in` | `SRC-01..n -> COLLECTOR -> DEST` | Funds from different accounts gathered into one, then forwarded. The forwarded lump is larger than any single incoming chunk, so per-hop chain linking misses it — gather + pass-through carry the pattern. |
| `scatter_gather` | `SRC -> MID-01..n -> DEST` | Equal splits (a structuring-like signal) that recombine at the destination. |
| `tree` | `SRC -> level-1 accounts -> level-2 accounts -> … -> DEST` | Branching tree: funds split at every account and spread through many intermediaries (depth 1–3, ≤9 leaves), then recombine. Real mule networks spread like this, not in a straight line. Layout columns come from the backend (`col`/`row` per account), so the diagram draws the tree as a tree. |

## Controls

- **Funds slider** (₹1,000–₹50,00,000, log scale) — the total X. Every hop scales with it.
- **Path size** — intermediaries (layered, 1–5), source accounts (fan-in, 2–6) or split accounts (scatter, 2–6).
- **Delay between hops** (15min–48h, log scale) — the teaching knob: beyond the live
  **6h chain window** hops stop linking into chains; beyond the **12h pass-through
  window** re-sends stop counting as pass-through. Same structure, much lower score.
- **Intermediary retention %** — how much each pass-through account keeps before forwarding.
- **Repeats (1–5×)** — in live TAMR, `St` only reaches full weight after 3+ forwarded
  transfers, so repetition builds evidence the way repeated real passes do.
- **Play** — animates the funds hop by hop with live balances; clicking any transfer row jumps to it.
- **“Same X, four paths”** — re-scores all four modes at the current amount/retention/delay for comparison.

## Scoring

`intelligence/simulation/simulator.py` generates canonical-schema transfers, then
runs the **same detectors as the live pipeline**: temporal chains
(`find_chains`: 6h window, ₹2,000 floor, amount ratio 0.4×–1.02×) and 12h
pass-through (`passthrough_features`). Path score (0–100, bands match the app:
<50 Low, 50–69 Needs review, ≥70 High priority):

```
0.28·chain + 0.22·pass-through + 0.20·dwell-speed + 0.18·structure + 0.08·symmetry + 0.04·amount
```

Weights are simulator hypotheses, like TAMR's — stated in the code, not validated.
Per-account scores inherit the path score weighted by role (intermediaries highest).
Every prediction ships its component breakdown and plain-language factors, and the
usual caveat applies: patterns are not proof — payroll and marketplaces gather,
split and forward legitimately.

## API

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/api/simulate/modes` | The four path modes and descriptions |
| POST | `/api/simulate` | `{mode, total_amount, intermediaries?, source_count?, split_count?, retention_pct?, delay_hours?, repeats?}` → transfers, accounts, edges, prediction (score, band, verdict, components, factors), metrics |

Stateless: nothing is persisted and no real account is touched.

## Indicative scores (₹2,50,000, 2% retention, 1h hops)

| Scenario | Score | Band |
|---|---|---|
| Direct | ~3 | Low |
| Layered via 1 account | ~50 | Low (borderline) |
| Layered via 3 accounts | ~71 | High priority |
| Layered via 3, 24h hops | ~25 | Low (chain window broken) |
| Gather from 4 accounts | ~65 | Needs review |
| Split & recombine (4) | ~58 | Needs review |
| Layered via 3, repeated 3× | ~85 | High priority |
