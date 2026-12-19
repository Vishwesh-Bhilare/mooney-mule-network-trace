/* Business model — pitch page (static content, no payments).
   Source of truth for numbers: business_model/plans.py. Pricing is indicative and to be validated.
   Mode 2 (masked report) is built (masking_line/); Mode 1 (API) is roadmap. */

const MODES = [
  {
    name: "Mode 2 · Masked report", status: "Built", tag: "Up to 5,00,000 transactions / month", highlight: true,
    who: "Banks, co-operative banks, NBFCs and FinTechs below the API threshold.",
    points: [
      "The bank masks its own export inside its own perimeter with the TRACE masking tool",
      "Only the masked file is sent; account numbers and transaction IDs are replaced by random tokens",
      "TRACE analyses the masked data and returns a masked report",
      "Only the bank holds the vault, so only the bank can turn the report back into real account numbers",
    ],
  },
  {
    name: "Mode 1 · API access", status: "Roadmap", tag: "More than 5,00,000 transactions / month", highlight: false,
    who: "Larger banks, where shipping monthly files stops being practical.",
    points: [
      "API key access for continuous monitoring, with the Investigation Workspace",
      "Priced as a platform fee plus per-analyst seats",
      "Not released: until it ships, larger banks can run masked reports on slices of up to 5,00,000 transactions",
    ],
  },
];

const LINE = [
  { step: "1 · Intake", side: "Bank", text: "The bank employee drops the raw export into the masking tool. It runs on the bank's machine; the raw file never leaves." },
  { step: "2 · Minimise", side: "Bank", text: "Only the columns TRACE needs are kept. Names, phone numbers, IFSC codes, narrations: dropped, never passed through." },
  { step: "3 · Mask", side: "Bank", text: "Every account number and transaction ID becomes a random token (account 1 → ACC_7K3M9Q). The same account gets the same token everywhere, so the money trail stays intact." },
  { step: "4 · Leak check", side: "Bank", text: "Before anything is released, the tool checks that no real identifier survives anywhere in the output. If one does, nothing is written." },
  { step: "5 · Analyse", side: "TRACE", text: "TRACE and its model only ever see tokens. The analysis side refuses any file that is not masked." },
  { step: "6 · Un-mask", side: "Bank", text: "The bank applies its encrypted vault to the masked report and reads it with real account numbers. TRACE never holds the key." },
];

const BANDS = [
  { band: "Small", rows: "up to 1,00,000 transactions", price: "₹25,000", per: "per report" },
  { band: "Medium", rows: "1,00,001 to 2,50,000", price: "₹60,000", per: "per report" },
  { band: "Large", rows: "2,50,001 to 5,00,000", price: "₹1,10,000", per: "per report" },
];

const VALUE = [
  { title: "Network-level visibility", text: "A bank flags one ordinary-looking ₹50,000 transfer. TRACE shows the 30 accounts behind it, which transaction-level monitoring alone misses." },
  { title: "Evidence an investigator can check", text: "Every score traces to transaction IDs and timestamps. Reports are built only from stored evidence, with no invented findings." },
  { title: "Data stays under the bank's control", text: "TRACE never sees a real account number. The mapping lives in an encrypted vault that only the bank can open." },
  { title: "Fewer repetitive false positives", text: "Marketplace hubs and payroll bursts are treated as hard negatives, not alerts." },
];

const ROADMAP = [
  { step: "Masked-report service", text: "Masking line, TRACE-side analysis and bank-side un-masking, on labelled synthetic data.", today: true },
  { step: "Pilot with one small bank or NBFC", text: "Run the masking tool on a real export in the bank's environment, with their security review.", today: false },
  { step: "Annual masked-report plan", text: "Twelve prepaid monthly reports at a discount, onboarding waived.", today: false },
  { step: "API access", text: "API keys, per-analyst seats and continuous monitoring for banks above the threshold.", today: false },
];

export default function BusinessPage() {
  return (
    <main className="page">
      <h1>Business model</h1>
      <p className="mute" style={{ maxWidth: 760 }}>
        TRACE is a B2B financial-crime intelligence layer for banks, NBFCs and FinTechs. Banks cannot hand
        over their transaction records, so TRACE comes in two modes chosen by monthly transaction volume. The
        first one built lets a bank get a network-level report <b>without TRACE ever seeing a real account number.</b>
      </p>

      <h2 style={{ marginTop: 28 }}>Two ways to work with TRACE</h2>
      <section className="grid" style={{ gridTemplateColumns: "repeat(auto-fit,minmax(300px,1fr))" }}>
        {MODES.map((m) => (
          <div className="card" key={m.name} style={m.highlight ? { borderColor: "#0f766e", borderWidth: 2 } : undefined}>
            <div className="row" style={{ justifyContent: "space-between" }}>
              <b>{m.name}</b>
              <span className={m.highlight ? "badge on" : "badge"}>{m.status}</span>
            </div>
            <div className="stat" style={{ marginTop: 10, fontSize: "1.1rem" }}>{m.tag}</div>
            <p className="small mute">{m.who}</p>
            <ul className="small" style={{ marginBottom: 0, paddingLeft: 18 }}>
              {m.points.map((p) => <li key={p}>{p}</li>)}
            </ul>
          </div>
        ))}
      </section>

      <h2 style={{ marginTop: 28 }}>The masking line</h2>
      <section className="card">
        <ol style={{ margin: 0, paddingLeft: 20 }}>
          {LINE.map((l) => (
            <li key={l.step} style={{ marginBottom: 8 }}>
              <b>{l.step}</b> <span className={l.side === "TRACE" ? "badge" : "badge on"}>{l.side} side</span>
              <div className="small mute">{l.text}</div>
            </li>
          ))}
        </ol>
      </section>

      <h2 style={{ marginTop: 28 }}>Pricing: masked report</h2>
      <section className="grid" style={{ gridTemplateColumns: "repeat(auto-fit,minmax(220px,1fr))" }}>
        {BANDS.map((b) => (
          <div className="card" key={b.band}>
            <b>{b.band}</b>
            <div className="stat" style={{ marginTop: 10 }}>{b.price}</div>
            <div className="mute small">{b.per}</div>
            <p className="small" style={{ marginBottom: 0 }}>{b.rows}</p>
          </div>
        ))}
        <div className="card">
          <b>Annual plan</b>
          <div className="stat" style={{ marginTop: 10 }}>20% off</div>
          <div className="mute small">12 prepaid monthly reports</div>
          <p className="small" style={{ marginBottom: 0 }}>One-time onboarding fee of ₹50,000 (masking-tool setup, vault key setup, security review) waived.</p>
        </div>
      </section>
      <p className="small mute" style={{ marginTop: 8 }}>
        API access (roadmap, indicative): ₹12,00,000 per year platform fee including 5 analyst seats, ₹1,50,000 per
        extra seat. All figures are hypotheses to validate with customers, not live prices; no payment is taken in this demo.
      </p>

      <h2 style={{ marginTop: 28 }}>Why a bank would buy</h2>
      <section className="grid" style={{ gridTemplateColumns: "repeat(auto-fit,minmax(220px,1fr))" }}>
        {VALUE.map((v) => (
          <div className="card" key={v.title}>
            <div className="lbl" style={{ fontWeight: 600, color: "inherit" }}>{v.title}</div>
            <p className="small" style={{ marginBottom: 0 }}>{v.text}</p>
          </div>
        ))}
      </section>

      <h2 style={{ marginTop: 28 }}>Go-to-market roadmap</h2>
      <section className="card">
        <ol style={{ margin: 0, paddingLeft: 20 }}>
          {ROADMAP.map((r) => (
            <li key={r.step} style={{ marginBottom: 8 }}>
              <b>{r.step}</b> <span className={r.today ? "badge on" : "badge"}>{r.today ? "In product today" : "Roadmap"}</span>
              <div className="small mute">{r.text}</div>
            </li>
          ))}
        </ol>
      </section>

      <section className="card" style={{ marginTop: 16 }}>
        <div className="lbl" style={{ fontWeight: 600, color: "inherit" }}>Honest caveats</div>
        <p className="small" style={{ marginBottom: 0 }}>
          Masking pseudonymises data; it does not anonymise it. Amounts, times and the shape of the transfer graph
          are kept because detection needs them, so a determined party with outside knowledge could still try to
          re-identify accounts. Legal and RBI / data-protection review is required before any real deployment.
          TRACE is an analyst-support system: scores rank accounts for review and are not findings of wrongdoing.
          Demo data is synthetic and detection figures come from that synthetic benchmark.
        </p>
      </section>
    </main>
  );
}
