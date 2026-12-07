"use client";
import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { api, msg, type CaseRow } from "@/lib/api";

const STATUSES = ["", "open", "in_review", "escalated", "closed"];

export default function Investigations() {
  const [cases, setCases] = useState<CaseRow[]>([]);
  const [status, setStatus] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(() => {
    setLoading(true); setError(null);
    api.cases(status || undefined)
      .then(setCases)
      .catch((e) => setError(msg(e)))
      .finally(() => setLoading(false));
  }, [status]);

  useEffect(() => { load(); }, [load]);

  return (
    <main className="page">
      <h1>Investigation Workspace</h1>
      <p className="mute">Cases opened from detected networks. Open one to review the evidence report, timeline and analyst notes.</p>
      <div className="row">
        <label className="mute small">Status{" "}
          <select value={status} onChange={(e) => setStatus(e.target.value)}>
            {STATUSES.map((s) => <option key={s || "all"} value={s}>{s || "all"}</option>)}
          </select>
        </label>
        <button onClick={load}>Refresh</button>
      </div>
      {error && <p className="err">{error}</p>}
      {loading ? <p className="mute">Loading cases…</p> : !cases.length ? (
        <p className="mute">No cases yet. Open one from a network in the <Link className="lnk" href="/explorer">Network Explorer</Link> (“Open case + report”).</p>
      ) : (
        <table>
          <thead><tr><th>Case</th><th>Network</th><th>Status</th><th>Opened</th><th>Analysis</th></tr></thead>
          <tbody>
            {cases.map((c) => (
              <tr key={c.id} className="case-row">
                <td><Link className="lnk" href={`/investigations/${c.id}`}>{c.title}</Link></td>
                <td><code>{c.network_id ?? "—"}</code></td>
                <td><span className="badge">{c.status}</span></td>
                <td className="mute">{(c.created_at ?? "").slice(0, 16).replace("T", " ")}</td>
                <td className="mute"><code>{c.analysis_id ?? "—"}</code></td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </main>
  );
}
