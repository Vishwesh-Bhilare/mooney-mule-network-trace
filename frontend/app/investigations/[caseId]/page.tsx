"use client";
import { use, useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { API, api, msg, type CaseReport, type CaseRow } from "@/lib/api";
import { fmtDay, fmtDayTime } from "@/lib/format";
import { inr, riskColor } from "@/lib/risk";

const STATUSES = [
  { v: "open", label: "Open" },
  { v: "in_review", label: "In review" },
  { v: "escalated", label: "Escalated" },
  { v: "closed", label: "Closed" },
];

export default function InvestigationDetail({ params }: { params: Promise<{ caseId: string }> }) {
  const caseId = decodeURIComponent(use(params).caseId);
  const [caze, setCaze] = useState<CaseRow | null>(null);
  const [report, setReport] = useState<CaseReport | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [status, setStatus] = useState("open");
  const [notes, setNotes] = useState("");
  const [busy, setBusy] = useState(false);
  const [saved, setSaved] = useState<string | null>(null);
  const [showCount, setShowCount] = useState(12);

  const load = useCallback(() => {
    setLoading(true); setError(null);
    Promise.all([api.caseDetail(caseId), api.caseReport(caseId)])
      .then(([c, r]) => { setCaze(c); setReport(r); setStatus(c.status); setNotes(c.notes ?? ""); })
      .catch((e) => setError(msg(e)))
      .finally(() => setLoading(false));
  }, [caseId]);

  useEffect(() => { load(); }, [load]);

  const save = async () => {
    setBusy(true); setSaved(null); setError(null);
    try {
      await api.updateCase(caseId, { status, notes });
      setSaved("Saved.");
      load();
    } catch (e) {
      setError(msg(e));
    } finally {
      setBusy(false);
    }
  };

  if (loading) return <main className="page"><p className="mute">Loading case…</p></main>;
  if (error && !caze) return <main className="page"><p className="err">{error}</p><Link className="lnk" href="/investigations">← all cases</Link></main>;
  if (!caze || !report) return null;

  const n = report.network;
  const timeline = report.timeline;
  const shown = timeline.slice(0, showCount);
  const internalCount = report.internal_edges.reduce((s, e) => s + e.count, 0);
  const firstDay = timeline[0]?.timestamp ?? null;
  const lastDay = timeline[timeline.length - 1]?.timestamp ?? null;
  const hasEvidence = report.evidence.chains.length > 0 || report.evidence.cycles.length > 0;

  return (
    <main className="page">
      <p className="mute small" style={{ margin: "0 0 2px" }}>
        <Link className="lnk" href="/investigations">Cases</Link> / opened from {caze.network_id ?? "—"}
      </p>
      <div className="extop">
        <h1>{caze.title}</h1>
        <div className="row">
          <a className="btn" style={{ padding: "7px 13px", borderRadius: 6, border: "1px solid #ccd4cf", background: "#fff", fontWeight: 600 }}
            href={`${API}/api/cases/${caseId}/report?format=md`} target="_blank" rel="noreferrer">Download report</a>
          <button className="btn-primary" disabled={busy} onClick={save}>{busy ? "Saving…" : "Save case"}</button>
        </div>
      </div>
      <p className="mute small">
        Case <code>{caze.id}</code> · opened {(caze.created_at ?? "").slice(0, 16).replace("T", " ")}
        {caze.created_by ? ` by ${caze.created_by}` : ""} · analysis <code>{caze.analysis_id}</code>
      </p>
      {error && <p className="err">{error}</p>}
      {saved && <p className="mute small">{saved}</p>}

      <div style={{ display: "grid", gridTemplateColumns: "1.9fr 1fr", gap: 14, alignItems: "start", marginTop: 12 }}>
        <div style={{ display: "grid", gap: 14 }}>
          <section className="card">
            <h2>Summary</h2>
            <p style={{ fontSize: 16, lineHeight: 1.55, margin: "6px 0 10px" }}>
              Between {fmtDay(n.first_tx ?? firstDay)} and {fmtDay(n.last_tx ?? lastDay)}, these {n.size} accounts made {internalCount} transfers
              to each other worth {inr(n.internal_volume ?? 0)}.{" "}
              {n.coordination !== null ? `${Math.round(n.coordination)}% of their outgoing money stayed inside the group.` : ""}
            </p>
            <p className="mute" style={{ margin: 0 }}>This describes observed transfers. It does not establish where any particular rupee went, or why.</p>
          </section>

          <section className="card">
            <h2>Evidence, in time order</h2>
            {timeline.length ? (
              <>
                <table>
                  <thead><tr><th>When</th><th>Transfer</th><th style={{ textAlign: "right" }}>Amount</th><th>Reference</th></tr></thead>
                  <tbody>
                    {shown.map((t) => (
                      <tr key={t.transaction_id}>
                        <td className="mute" style={{ whiteSpace: "nowrap" }}>{fmtDayTime(t.timestamp)}</td>
                        <td>{t.source} to {t.target}</td>
                        <td style={{ textAlign: "right" }}>{inr(t.amount)}</td>
                        <td><code>{t.transaction_id}</code></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
                <p className="mute small" style={{ marginBottom: 0 }}>
                  Showing {shown.length} of {timeline.length} transfers
                  {showCount < timeline.length && (
                    <> · <button className="lnk" style={{ border: 0, background: "none", padding: 0, color: "#14565e", fontWeight: 600 }} onClick={() => setShowCount((c) => c + 12)}>show more</button></>
                  )}
                </p>
              </>
            ) : <p className="mute">No evidence transfers recorded for this case.</p>}
          </section>

          {hasEvidence && (
            <section className="card">
              <h2>Transfer chains and cycles</h2>
              {report.evidence.chains.length > 0 && (
                <>
                  <p className="lbl">Forwarding chains (observed sequences)</p>
                  <ul>
                    {report.evidence.chains.slice(0, 10).map((ch, i) => (
                      <li key={i}>{ch.hops} transfers · {ch.accounts.join(", ")} · <code>{ch.transaction_ids.join(", ")}</code></li>
                    ))}
                  </ul>
                </>
              )}
              {report.evidence.cycles.length > 0 && (
                <>
                  <p className="lbl">Cycles</p>
                  <ul>
                    {report.evidence.cycles.slice(0, 10).map((ch, i) => (
                      <li key={i}>{ch.hops} transfers · {ch.accounts.join(", ")} · <code>{ch.transaction_ids.join(", ")}</code></li>
                    ))}
                  </ul>
                </>
              )}
              <p className="mute small">Observed transfer sequences, not fund attribution.</p>
            </section>
          )}
        </div>

        <div style={{ display: "grid", gap: 14 }}>
          <section className="card">
            <h2>Your decision</h2>
            {STATUSES.map((s) => (
              <button key={s.v} className={`opt${status === s.v ? " on" : ""}`} onClick={() => setStatus(s.v)}>{s.label}</button>
            ))}
            <p className="lbl" style={{ marginTop: 12 }}>Notes</p>
            <textarea value={notes} onChange={(e) => setNotes(e.target.value)} placeholder="What did you check? What is still unclear?" />
          </section>

          <section className="card">
            <h2>Accounts</h2>
            {report.accounts.map((a) => (
              <div className="txrow" key={a.account_id} style={{ padding: "8px 0" }}>
                <Link className="lnk" href={`/accounts/${encodeURIComponent(a.account_id)}`} style={{ color: "#22303e" }}>{a.account_id}</Link>
                <b style={{ color: a.risk !== null ? riskColor(a.risk) : undefined }}>{a.risk !== null ? Math.round(a.risk) : "—"}</b>
              </div>
            ))}
          </section>

          <section className="card">
            <h2>Caveats</h2>
            <ul className="mute small">{report.caveats.map((c) => <li key={c}>{c}</li>)}</ul>
            <p className="mute small">Generated {report.generated_at.replace("T", " ").slice(0, 19)} from stored evidence only.</p>
          </section>
        </div>
      </div>
    </main>
  );
}
