# Admin queue & cyber-crime complaints

How a bank admin employee works a suspected mule network from model
prediction to a filed complaint — without browsing the full transaction graph.

## Flow

1. **Model flags networks.** The pipeline groups likely mule accounts into
   `NetworkAlert`s (evidence-linked chains/cycles, high TAMR risk). Everything
   below happens per flagged network, never per raw transaction dump.
2. **Admin queue** (`/admin`, `GET /api/admin/queue` — admin token required).
   Lists only flagged networks at/above a risk floor (default 50), with member
   risks, control counts and any existing complaint.
3. **Stop the network.** *Hold network* sets every member account to `held`
   in TRACE (`POST /api/admin/networks/{id}/hold`); *Release* undoes it.
   These are TRACE-internal flags (audit-logged): TRACE never freezes a real
   bank account. In a production bank integration this is where the core-
   banking hold API would be called.
4. **Generate the report.** *Generate attention complaint report*
   (`POST /api/admin/networks/{id}/attention-report`) runs the self-attention
   transformer in `intelligence/attention_report.py` — one token per flagged
   account, features = its TAMR prediction (`R, Sg, Sb, St, Sf`) plus inflow/
   outflow share, chain depth, cycle membership and in-network degree. One
   multi-head (2-head) scaled dot-product encoder layer (NumPy,
   deterministic seeded projections, **not** trained on labelled complaints)
   yields, per account, attention received/influence, and the
   primary-subject account (highest influence). Strongest attention pairs are
   annotated with the real transfers observed between them, alongside the
   stored chain/cycle evidence and timeline. The draft is persisted
   (`cyber_complaints` table).
5. **Cross-verify.** The admin must tick every checklist item (evidence
   transactions checked, amounts/roles verified, legitimate explanation ruled
   out, holder identity confirmed from KYC, flagged-network-only scope) and
   add notes, then *Verify* — or *Reject* with a recorded reason. A draft
   cannot be verified with an incomplete checklist.
6. **File to Cyber Crime.** *File complaint*
   (`POST /api/admin/complaints/{id}/file`, verified drafts only) records a
   complaint reference (`CC-<year>-<id>`, or the portal reference the admin
   pastes in), marks every network account `complaint_filed` in TRACE, and the
   downloadable complaint pack (`GET .../complaints/{id}/report?format=md`)
   is submitted on the Cyber Crime portal / bank nodal cell. Action against
   the account holder or the scammer is then taken by the bank/cyber cell —
   TRACE only records the filing. The primary subject is the highest-risk
   account; the actual scammer is usually further upstream, and mules may be
   unwitting victims — which is why KYC confirmation is a required check.

## Caveats (also in every generated report)

- Scores rank accounts/networks for review; they are not findings of wrongdoing.
- Chains/cycles are observed transfer sequences, not attribution of funds.
- Legitimate activity (payroll, marketplaces, agent banking) can look similar.
- The attention encoder is deterministic and untrained; re-running it on the
  same stored features reproduces the same report for audit.
