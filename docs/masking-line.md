# Masking line and business model

Banks cannot hand over transaction records. TRACE therefore has two delivery modes, chosen by monthly
transaction volume. **Mode 2 (masked report) is built; Mode 1 (API) is roadmap.**
Source of truth for the numbers: `business_model/plans.py`. All prices are indicative hypotheses.

## 1. Business model

| | Mode 2: masked report (built) | Mode 1: API access (roadmap) |
|---|---|---|
| Who | up to **500,000** transactions / month | strictly **more than 500,000** / month |
| How | bank masks its own export, sends the masked file, gets a report back | API key, continuous monitoring |
| Price | per report: S ≤100k **₹25,000**, M ≤250k **₹60,000**, L ≤500k **₹1,10,000** | platform ₹12,00,000 / yr incl. 5 analyst seats, extra seat ₹1,50,000 / yr |
| Plans | annual: 12 prepaid reports, 20% off, ₹50,000 onboarding waived | negotiated above 1 crore tx / month |

Why 500,000: it is what one report job processes (measured: 499,000 rows masks in 9 s and analyses in 53 s;
235,000 rows analyses in 21 s). Below the threshold a bank's whole month fits one dataset; above it, files stop
being practical and an API is the right shape. Until the API ships, larger banks can run masked reports on
slices of up to 500,000 rows (transfers spanning two slices cannot be linked).

## 2. The masking line

```
BANK SIDE (inside the bank's perimeter)                    TRACE SIDE
raw export ─▶ intake ─▶ minimise ─▶ tokenise ─▶ leak check ─▶ masked CSV ─▶ analyse ─▶ masked report
                                      │                          │                          │
                                      ▼                          ▼ (only this leaves)       ▼
                                 vault.enc (stays)                                    back to the bank
                                      └──────────── un-mask ◀────────────────────────────┘
                                                    real report (bank only)
```

- **Intake**: reads every column as text, so account numbers keep their leading zeros.
- **Minimise (allowlist)**: only `transaction_id, source_account, destination_account, amount, timestamp` and
  optionally `transaction_type, channel, label` survive. Every other column is dropped; the column *names* are
  reported, never the values.
- **Tokenise**: `source_account` and `destination_account` share one namespace (`ACC_xxxxxx`), `transaction_id`
  gets `TXN_xxxxxx`. Tokens are random (not derived from the value, not in order of appearance), one-to-one, and
  never equal to a raw value. The same account gets the same token everywhere, so the graph is intact.
- **Free-text guard**: `transaction_type`, `channel`, `label` must look like short codes; anything else becomes `OTHER`.
- **Leak check**: hard gate. If any raw identifier survives in an identifier or categorical column, or the mapping
  is not one-to-one, nothing is written (`LeakError`).
- **Vault** (`vault.enc`): the only place real values and tokens meet. scrypt-derived key, Fernet (AES, authenticated),
  file mode 600, passphrase of at least 12 characters, refuses to overwrite. Wrong passphrase or tampering is detected.
- **Analyse** (`masking_line/analysis_side.py`): refuses any file whose identifiers are not tokens, and never imports
  the vault (a test enforces this). The masked CSV also works unchanged with the existing `/api/data/upload`.
- **Un-mask**: bank applies the vault to the masked report; refuses a report from another job; unknown tokens are an error.

Kept as they are, because detection needs them: **amounts and timestamps**.

## 3. Run it

```bash
export TRACE_VAULT_PASSPHRASE='a long passphrase'          # or omit it and you will be prompted
python -m masking_line mask    --input raw.csv --out-dir to_send --vault /secure/bank/vault.enc --monthly-tx 120000   # BANK
python -m masking_line analyse --masked to_send/masked_transactions.csv --out-dir trace_out                           # TRACE
python -m masking_line unmask  --report trace_out/report_masked.json --vault /secure/bank/vault.enc --out-dir result # BANK
python -m masking_line plans   --monthly-tx 120000         # which mode, indicative price
python -m masking_line demo                                # whole round trip on synthetic data
```

Send TRACE only `masked_transactions.csv` and `manifest.json`. Never send `vault.enc`.

## 4. In the UI and API

UI: **Masking line** in the sidebar (`/masking`). Pick "Use a sample bank export" (synthetic) or upload your own CSV, then:
1. **Bank side**: mask. Shows the leak check, tokenised counts, dropped columns, the quote, and the first rows before and after.
2. **TRACE side**: analyse the masked file. Shows the networks (tokens only). When saved, **Open in the review queue** shows the
   same masked analysis in the normal TRACE screens (saving to PostgreSQL can take a minute or two for large files).
3. **Bank side**: un-mask with the vault passphrase. Shows real account numbers; download as md/json. Nothing is stored server-side.

The "Which mode is a bank in?" box on that page applies the routing rule and shows the indicative price.

API (`/api/masking`, all JSON): `GET /config`, `GET /plans?monthly_tx=`, `GET /jobs`, `GET /jobs/{id}`, `DELETE /jobs/{id}`;
TRACE side: `POST /trace/analyse/{id}`, `GET /trace/report/{id}?format=json|md`;
bank side (demo only): `POST /bank/mask` (multipart: file, passphrase, monthly_tx), `POST /bank/sample`, `POST /bank/unmask/{id}`.

Environment: `TRACE_MASKING_DIR` (default `masking_jobs`) and `TRACE_BANK_DEMO` (`1` default; `0` makes every bank-side endpoint
return 403, which is the production setting). Job folders: `to_send/` (what leaves the bank), `bank/` (vault; TRACE-side
endpoints never read it, and a test deletes it to prove that), `trace/` (reports). The raw upload is processed from a temp file
that is deleted straight after masking.

## 5. Honest limits

- **Pseudonymised, not anonymised.** Amounts, times and graph shape are kept, so a party with outside knowledge
  could try to re-identify accounts. Legal / RBI / data-protection review is needed before real use.
- If the vault or its passphrase is lost, nobody can un-mask a report. TRACE cannot recover it.
- **Scores differ slightly between masked and raw runs.** Betweenness sampling and Isolation Forest depend on
  account ordering, which random tokens change, so results also vary a little from one masking run to the next.
  Demo on 40,637 transactions, three runs: 5 or 6 of 6 networks had identical members (the other differed by
  borderline accounts), and network risk moved by 0.2 to 1.3 points. Per-account `St` and `Sf` are identical.
  Making Sg/Sb independent of label order is a follow-up.
- The masking tool runs on the bank's side. If a bank uploads the *raw* file to a TRACE-hosted page, masking would
  happen on TRACE's server and TRACE would see real values: do not build the upload that way.
- The bank-side endpoints are a **local demo**: the passphrase travels in the request and the vault sits on the same server as
  TRACE. Do not expose them on a shared or public server; set `TRACE_BANK_DEMO=0` there.
- Mode 1 (API) is not built. No billing, payments or tenancy are implemented; pricing is pitch material.
