# Route tracker (`/tracker`)

Branch: `feature/fund-flow-simulation`.

A scammer does not take scammed money directly into their main account — it hops
through other people's bank accounts (money mules) so the trail does not lead
straight back. **Every node on the tracker graph is a bank account; none of them
is presumed to be owned by the scammer.** Mule account holders are often victims.

## Selecting a route

Two ways to tell the model what to track, on the graph of the current analysis
(a detected network, or the top-risk accounts):

1. **Click in order** — click each account in the order the money moved
   (numbered rings on the graph). Click again to remove. Routes with gaps are
   bridged through observed transfers where TRACE can find them, and hops with
   no observed transfers are reported as missing — never invented.
2. **Source → destination** — click where the money left and where you want to
   trace it to; the model finds the observed path (time-ordered transfers
   first, then static shortest path).

## What tracking returns

- **Hop-by-hop table** — transfers, total amount and time window per hop, plus
  per-account TAMR (Sg/Sb/St/Sf), route in/out and retained amounts.
- **Money-mule route prediction (0–100)** — same bands as the app (<50 Low,
  50–69 Needs review, ≥70 High priority):

  ```
  0.30·intermediary TAMR + 0.20·temporal chain + 0.20·pass-through (St)
  + 0.10·dwell speed + 0.10·structure/betweenness + 0.05·conservation + 0.05·amount
  ```

  Chain evidence is computed for the *selected route's own hops* (a direct hop
  earns no chain credit just because its accounts chain elsewhere).
- **Upstream / downstream expansion** — who funded the selected source, and
  where the destination sent funds next (2 steps). One click extends the route
  to those accounts and re-tracks, because a mule trail rarely starts or ends
  where you clicked.
- Factors in plain language (pass-through %, dwell, funnel/cycle notes) and the
  standard caveat: observed transfers, not fund attribution; scores rank routes
  for review and are not findings of wrongdoing.

## API

| Method | Endpoint | Purpose |
|---|---|---|
| GET | `/api/route/graph?analysis_id=&network_id=` | Selectable account graph (nodes with TAMR components, aggregated transfer edges). Without `network_id`: top-risk accounts (default 120). |
| POST | `/api/route/track` | `{analysis_id, path:[...]}` or `{analysis_id, source, destination}` → resolved path, hops, accounts, upstream/downstream, prediction, metrics |

Logic lives in `intelligence/route_tracking.py` (pure, unit-tested against the
pipeline's ring fixture); endpoints are in `backend/app/main.py` next to the
other analysis-scoped routes.
