"use client";
import { use, useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { API, api, msg, type CaseReport, type CaseRow } from "@/lib/api";
import { inr, riskColor } from "@/lib/risk";

const STATUSES = ["open", "in_review", "escalated", "closed"];
const fmt = (v: number | null) => (v === null ? "n/a" : v.toFixed(1));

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
      const updated = await api.updateCase(caseId, { status, notes });
      setCaze(updated);
      setSaved("Saved.");
      load();
    } catch (e) {
      setError(msg(e));
    } finally {
      setBusy(false);
    }
  };

  if (loading) return <main className="page"><p className="mute">Loading case…</p></main>;
  if (error && !caze) return <main className="page"><p className="err">{error}</p><Link className="lnk" href="/investigations">← all investigations</Link></main>;
  if (!caze || !report) return null;

  const n = report.network;
  const timeline = report.timeline.slice(0, 100);

  return (
    <main className="page">
      <Link className="lnk small" href="/investigations">← Investigation Workspace</Link>
      <h1>{caze.title}</h1>
      <p className="mute small">
        Case <code>{caze.id}</code> · status <span className="badge">{caze.status}</span> · opened {(caze.created_at ?? "").slice(0, 16).replace("T", " ")}
        {caze.created_by ? ` by ${caze.created_by}` : ""} · analysis <code>{caze.analysis_id}</code> · dataset <code>{report.dataset_id}</code>
      </p>
      {error && <p className="err">{error}</p>}

      <section className="card">
        <div className="row">
          <label className="mute small">Status{" "}
            <select value={status} onChange={(e) => setStatus(e.target.value)}>
              {STATUSES.map((s) => <option key={s} value={s}>{s}</option>)}
            </select>
          </label>
          <a className="lnk" href={`${API}/api/cases/${caseId}/report?format=md`} target="_blank" rel="noreferrer">Download report (.md)</a>
          <a className="lnk" href={`${API}/api/cases/${caseId}/report`} target="_blank" rel="noreferrer">Report (JSON)</a>
        </div>
        <label className="mute small" style={{ display: "block", marginTop: 10 }}>
          Analyst notes
          <textarea value={notes} onChange={(e) => setNotes(e.target.value)} placeholder="Notes, decisions, next steps…" />
        </label>
        <div className="row" style={{ marginTop: 8 }}>
          <button className="btn" disabled={busy} onClick={save}>{busy ? "Saving…" : "Save case"}</button>
          {saved && <span className="mute small">{saved}</span>}
        </div>
      </section>

      <div className="banner">
        <b>Network {n.network_id}</b> — {n.size} accounts · risk{" "}
        <b style={{ color: n.risk !== null ? riskColor(n.risk) : undefined }}>{fmt(n.risk)}</b>{" "}
        (mean {fmt(n.mean_risk)}, P90 {fmt(n.p90_risk)}) · coordination {n.coordination !== null ? `${n.coordination.toFixed(0)}%` : "n/a"} ·
        internal volume {n.internal_volume !== null ? inr(n.internal_volume) : "n/a"}
      </div>

      <div className="cols">
        <section className="card">
          <h2 className="lbl">Caveats</h2>
          <ul>{report.caveats.map((c) => <li key={c}>{c}</li>)}</ul>
        </section>
        <section className="card">
          <h2 className="lbl">Evidence summary</h2>
          <p>
            Forwarding chains: <b>{report.evidence.chains.length}</b> · cycles: <b>{report.evidence.cycles.length}</b> ·
            timeline transfers: <b>{report.timeline.length}</b>{report.timeline_truncated ? " (capped)" : ""}
          </p>
          <h2 className="lbl">Forwarding chains (observed sequences)</h2>
          {report.evidence.chains.length ? (
            <ul>{report.evidence.chains.slice(0, 10).map((ch, i) => (
              <li key={i}>{ch.hops} transfers · {ch.accounts.join(", ")} · <code>{ch.transaction_ids.join(", ")}</code></li>
            ))}</ul>
          ) : <p className="mute">None recorded.</p>}
          <h2 className="lbl">Cycles</h2>
          {report.evidence.cycles.length ? (
            <ul>{report.evidence.cycles.slice(0, 10).map((ch, i) => (
              <li key={i}>{ch.hops} transfers · {ch.accounts.join(", ")} · <code>{ch.transaction_ids.join(", ")}</code></li>
            ))}</ul>
          ) : <p className="mute">None recorded.</p>}
        </section>
      </div>

      <h2 className="lbl">Accounts in this network (by risk)</h2>
      <table>
        <thead><tr><th>Account</th><th>Risk</th><th>Sg</th><th>Sb</th><th>St</th><th>Sf</th><th>Inflow</th><th>Outflow</th><th>Why flagged</th></tr></thead>
        <tbody>
          {report.accounts.map((a) => (
            <tr key={a.account_id}>
              <td><Link className="lnk" href={`/accounts/${encodeURIComponent(a.account_id)}`}>{a.account_id}</Link></td>
              <td style={{ color: a.risk !== null ? riskColor(a.risk) : undefined }}><b>{fmt(a.risk)}</b></td>
              {(["Sg", "Sb", "St", "Sf"] as const).map((k) => (
                <td key={k} className="mute">{fmt(a.components[k]?.score ?? null)}</td>
              ))}
              <td className="mute">{a.inflow !== null ? inr(a.inflow) : "n/a"}</td>
              <td className="mute">{a.outflow !== null ? inr(a.outflow) : "n/a"}</td>
              <td className="mute">{a.factors.join("; ") || "—"}</td>
            </tr>
          ))}
        </tbody>
      </table>

      <h2 className="lbl">Transfers inside the network</h2>
      <table>
        <thead><tr><th>From</th><th>To</th><th style={{ textAlign: "right" }}>Transfers</th><th style={{ textAlign: "right" }}>Amount</th></tr></thead>
        <tbody>
          {report.internal_edges.map((e) => (
            <tr key={`${e.source}>${e.target}`}>
              <td>{e.source}</td><td>{e.target}</td>
              <td style={{ textAlign: "right" }}>{e.count}</td>
              <td style={{ textAlign: "right" }}>{inr(e.amount)}</td>
            </tr>
          ))}
        </tbody>
      </table>

      <h2 className="lbl">Evidence timeline {timeline.length < report.timeline.length ? `(first ${timeline.length} of ${report.timeline.length})` : ""}</h2>
      <table>
        <thead><tr><th>Time</th><th>Transaction</th><th>From → To</th><th style={{ textAlign: "right" }}>Amount</th></tr></thead>
        <tbody>
          {timeline.map((t) => (
            <tr key={t.transaction_id}>
              <td className="mute">{(t.timestamp ?? "").replace("T", " ").slice(0, 19)}</td>
              <td><code>{t.transaction_id}</code></td>
              <td>{t.source} → {t.target}</td>
              <td style={{ textAlign: "right" }}>{inr(t.amount)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="mute small">Generated {report.generated_at.replace("T", " ").slice(0, 19)} from stored evidence only.</p>
    </main>
  );
}
