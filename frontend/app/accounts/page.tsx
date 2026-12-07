"use client";
import { useEffect, useState, type FormEvent } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useAnalysis } from "@/components/AnalysisContext";
import { api, msg, type AccountCard } from "@/lib/api";
import { riskColor } from "@/lib/risk";

export default function AccountsLanding() {
  const { current } = useAnalysis();
  const aid = current?.analysis_id ?? null;
  const router = useRouter();
  const [term, setTerm] = useState("");
  const [top, setTop] = useState<AccountCard[]>([]);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    setTop([]); setErr(null);
    if (!aid) return;
    api.alerts(aid, 10).then(setTop).catch((e) => setErr(msg(e)));
  }, [aid]);

  const go = (e: FormEvent) => {
    e.preventDefault();
    const id = term.trim();
    if (id) router.push(`/accounts/${encodeURIComponent(id)}`);
  };

  return (
    <main className="page">
      <h1>Account Intelligence</h1>
      <p className="mute">
        Risk breakdown, evidence and transaction history for one account in the selected analysis
        {!current ? " — select an analysis first." : <> (<code>{current.analysis_id}</code>).</>}
      </p>
      <form className="row" onSubmit={go}>
        <input placeholder="Account ID, e.g. ACC01935" value={term} onChange={(e) => setTerm(e.target.value)} style={{ minWidth: 260 }} />
        <button className="btn" type="submit" disabled={!term.trim()}>Open account</button>
      </form>
      {err && <p className="err">{err}</p>}
      <h2 className="lbl">Highest-risk accounts in this analysis</h2>
      {!top.length && <p className="mute">No alerts loaded.</p>}
      <table>
        <thead><tr><th>Account</th><th>Risk</th><th>Top factor</th></tr></thead>
        <tbody>
          {top.map((a) => (
            <tr key={a.account_id}>
              <td><Link className="lnk" href={`/accounts/${encodeURIComponent(a.account_id)}`}>{a.account_id}</Link></td>
              <td style={{ color: riskColor(a.risk) }}><b>{a.risk.toFixed(1)}</b></td>
              <td className="mute">{a.factors[0] ?? "—"}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </main>
  );
}
