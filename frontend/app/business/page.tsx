/* Business model — hackathon pitch page (static content, no payments).
   Source: docs/context.md §14. Pricing is indicative and to be validated;
   items marked "Roadmap" are not in the product yet. */

const REVENUE = [
  { title: "Annual enterprise subscriptions", text: "Core platform licence per institution — network intelligence, investigation workspace and evidence reports." },
  { title: "Transaction-monitoring API usage", text: "Metered analysis volume for institutions embedding TRACE in their monitoring stack." },
  { title: "Implementation & integration", text: "Connecting TRACE to a bank's own flags, complaints and transaction feeds — we meet their data where it is." },
  { title: "Premium investigation analytics", text: "Advanced workspace: route tracking, complaint packs, report exports and prioritised queues." },
  { title: "Private / on-premise deployment", text: "Bank data often cannot leave the bank. Enterprise tier runs TRACE inside the institution's perimeter." },
];

const TIERS = [
  {
    name: "Pilot", price: "₹1–3 lakh", per: "pilot engagement", highlight: false,
    points: [
      "Single institution workspace",
      "Network detection over the bank's own flagged accounts",
      "Investigation cases + evidence reports (transaction-level traceability)",
      "Named analyst seats for the pilot team",
      "Email support during evaluation",
    ],
  },
  {
    name: "Growth", price: "₹5–10 lakh", per: "per year", highlight: true,
    points: [
      "Everything in Pilot, for production AML / fraud teams",
      "API usage allowance for embedded monitoring",
      "Route tracker + premium investigation analytics",
      "Admin queue with hold / complaint workflow",
      "Priority support",
    ],
  },
  {
    name: "Enterprise", price: "Custom", per: "annual agreement", highlight: false,
    points: [
      "Private / on-premise deployment inside the bank",
      "SSO and enterprise-grade access controls (roadmap)",
      "Multi-entity / group-wide rollout (roadmap)",
      "Custom data integrations with bank systems (roadmap)",
      "SLA + dedicated deployment support",
    ],
  },
];

const VALUE = [
  { title: "Network-level visibility", text: "A bank flags one ordinary-looking ₹50,000 transfer. TRACE shows the 30 accounts behind it — transaction-level monitoring alone misses the ring." },
  { title: "Evidence an investigator can check", text: "Every score traces to transaction IDs, timestamps and stored transfers. Reports are built only from stored evidence — no invented findings." },
  { title: "Explainable prioritisation", text: "TAMR fuses graph, behaviour, pass-through and chain signals into scores analysts can defend — not a black box." },
  { title: "Less manual investigation time", text: "No more hand-assembling account graphs in spreadsheets: paths, timelines and case files are generated from the data." },
  { title: "Fewer repetitive false positives", text: "Marketplace hubs and payroll bursts — legitimate structures that look graph-suspicious — are treated as hard negatives, not alerts." },
];

const ROADMAP = [
  { step: "Hackathon MVP (this demo)", text: "End-to-end detection → network → case → evidence report, on labelled synthetic data.", today: true },
  { step: "Institution pilot", text: "Bank/NBFC brings its own flags; TRACE builds the network around them (flag import).", today: false },
  { step: "Paid pilot → subscription", text: "Convert the pilot into an annual subscription with API usage; integration services alongside.", today: false },
  { step: "Enterprise rollout", text: "Enterprise auth, multi-tenancy, on-premise deployment — subject to RBI, data-protection and institutional compliance requirements.", today: false },
];

export default function BusinessPage() {
  return (
    <main className="page">
      <h1>Business model</h1>
      <p className="mute" style={{ maxWidth: 760 }}>
        TRACE is a B2B financial-crime intelligence layer for banks, NBFCs, payment providers, FinTechs
        and their AML teams. A bank's existing rules, complaints or models flag an account — TRACE shows
        the mule network around it and produces evidence an investigator can check.
        <b> We don&rsquo;t just flag transactions. We help investigators understand the network behind them.</b>
      </p>

      <h2 style={{ marginTop: 28 }}>Who pays, and why</h2>
      <section className="grid" style={{ gridTemplateColumns: "repeat(auto-fit,minmax(220px,1fr))" }}>
        {VALUE.slice(0, 4).map((v) => (
          <div className="card" key={v.title}>
            <div className="lbl" style={{ fontWeight: 600, color: "inherit" }}>{v.title}</div>
            <p className="small" style={{ marginBottom: 0 }}>{v.text}</p>
          </div>
        ))}
      </section>
      <p className="small mute" style={{ marginTop: 8 }}>{VALUE[4].title}: {VALUE[4].text}</p>

      <h2 style={{ marginTop: 28 }}>How TRACE makes money</h2>
      <section className="grid" style={{ gridTemplateColumns: "repeat(auto-fit,minmax(220px,1fr))" }}>
        {REVENUE.map((r) => (
          <div className="card" key={r.title}>
            <div className="lbl" style={{ fontWeight: 600, color: "inherit" }}>{r.title}</div>
            <p className="small" style={{ marginBottom: 0 }}>{r.text}</p>
          </div>
        ))}
      </section>

      <h2 style={{ marginTop: 28 }}>Pricing</h2>
      <section className="grid" style={{ gridTemplateColumns: "repeat(auto-fit,minmax(260px,1fr))" }}>
        {TIERS.map((t) => (
          <div className="card" key={t.name} style={t.highlight ? { borderColor: "#0f766e", borderWidth: 2 } : undefined}>
            <div className="row" style={{ justifyContent: "space-between" }}>
              <b>{t.name}</b>
              {t.highlight
                ? <span className="badge on">Target plan</span>
                : <span className="badge">Roadmap items marked in text</span>}
            </div>
            <div className="stat" style={{ marginTop: 10 }}>{t.price}</div>
            <div className="mute small">{t.per}</div>
            <ul className="small" style={{ marginBottom: 0, paddingLeft: 18 }}>
              {t.points.map((p) => <li key={p}>{p}</li>)}
            </ul>
          </div>
        ))}
      </section>
      <p className="small mute" style={{ marginTop: 8 }}>
        Indicative ranges to validate with customers — not live prices, and no payment is taken in this demo.
        Subscriptions are contracted annually; API usage and implementation are charged alongside.
      </p>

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
        <div className="lbl" style={{ fontWeight: 600, color: "inherit" }}>Honest caveats (as stated in our documentation)</div>
        <p className="small" style={{ marginBottom: 0 }}>
          TRACE is an analyst-support system: it never freezes accounts or declares criminality, and scores rank
          accounts for review. Demo data is synthetic and clearly labelled; detection figures come from that
          synthetic benchmark, not real bank data. Commercial deployment must meet RBI requirements,
          data-protection obligations, information-security and institutional compliance policies.
        </p>
      </section>
    </main>
  );
}
