"use client";
import Link from "next/link";
import { useEffect, useState } from "react";
import { Bar, BarChart, CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { useAnalysis } from "@/components/AnalysisContext";
import { API, api, msg, type Overview } from "@/lib/api";
import { inr, riskColor } from "@/lib/risk";

const TICK = { fill: "#7d8ca8", fontSize: 11 };
const TIP = { contentStyle: { background: "#0d1628", border: "1px solid #1c2a44", color: "#d7e0f0" }, cursor: { fill: "rgba(255,255,255,0.04)" } };
const n0 = (v: number) => v.toLocaleString("en-IN");

function Stat({ label, value, tone }: { label: string; value: string; tone?: "red" | "amber" }) {
  return (
    <div className="card">
      <div className="lbl">{label}</div>
      <div className={`stat ${tone ?? ""}`}>{value}</div>
    </div>
  );
}

export default function OverviewPage() {
  const { current, loading, error } = useAnalysis();
  const aid = current?.analysis_id ?? null;
  const [data, setData] = useState<Overview | null>(null);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    setData(null);
    setErr(null);
    if (!aid) return;
    let alive = true;
    api.overview(aid)
      .then((d) => alive && setData(d))
      .catch((e) => alive && setErr(msg(e)));
    return () => {
      alive = false;
    };
  }, [aid]);

  if (error) return <main className="page"><p className="err">Cannot reach the API at {API}: {error}. Start it with <code>RELOAD=1 ./run.sh api</code>.</p></main>;
  if (loading) return <main className="page"><p className="mute">Loading analyses…</p></main>;
  if (!current) return <main className="page"><p className="mute">No analyses yet. Upload a CSV in the viewer at {API} and click Analyse.</p></main>;
  if (err) return <main className="page"><p className="err">{err}</p></main>;
  if (!data) return <main className="page"><p className="mute">Loading overview…</p></main>;

  const { review, high_priority: high } = data.thresholds;
  const hist = data.risk_histogram.map((b, i) => {
    const lo = i * 10;
    return {
      range: b.range,
      low: lo < review ? b.accounts : null,
      review: lo >= review && lo < high ? b.accounts : null,
      high: lo >= high ? b.accounts : null,
    };
  });

  return (
    <main className="page">
      <h1>Intelligence Overview</h1>
      <p className="mute">
        Analysis {data.analysis_id} · dataset {data.dataset_id} · {data.first_tx?.slice(0, 10)} to {data.last_tx?.slice(0, 10)}
      </p>

      <div className="grid">
        <Stat label="Transactions analysed" value={n0(data.transactions)} />
        <Stat label="Accounts" value={n0(data.accounts)} />
        <Stat label="Networks detected" value={n0(data.networks)} />
        <Stat label={`High priority (R ≥ ${high})`} value={n0(data.high_priority_accounts)} tone="red" />
        <Stat label={`Needs review (R ≥ ${review})`} value={n0(data.review_accounts)} tone="amber" />
        <Stat label="Total volume" value={inr(data.total_volume)} />
      </div>

      <div className="cols">
        <div className="card">
          <div className="lbl">Accounts by risk score</div>
          <div className="chart">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={hist}>
                <CartesianGrid stroke="#1c2a44" vertical={false} />
                <XAxis dataKey="range" tick={TICK} stroke="#1c2a44" tickLine={false} />
                <YAxis tick={TICK} stroke="#1c2a44" tickLine={false} />
                <Tooltip {...TIP} />
                <Bar dataKey="low" stackId="a" fill="#22d3ee" name="normal" />
                <Bar dataKey="review" stackId="a" fill="#f5a524" name="review" />
                <Bar dataKey="high" stackId="a" fill="#ef4444" name="high priority" />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>
        <div className="card">
          <div className="lbl">Transactions per day</div>
          <div className="chart">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={data.daily_activity}>
                <CartesianGrid stroke="#1c2a44" vertical={false} />
                <XAxis dataKey="date" tick={TICK} stroke="#1c2a44" tickLine={false} tickFormatter={(d: string) => d.slice(5)} />
                <YAxis tick={TICK} stroke="#1c2a44" tickLine={false} />
                <Tooltip {...TIP} />
                <Line type="monotone" dataKey="transactions" stroke="#22d3ee" dot={false} strokeWidth={2} />
              </LineChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>

      <div className="cols">
        <div className="card">
          <div className="lbl">Top networks ({data.accounts_in_networks} accounts in networks)</div>
          <table>
            <thead><tr><th>Network</th><th>Accounts</th><th>Risk</th><th>Coordination</th></tr></thead>
            <tbody>
              {data.top_networks.map((n) => (
                <tr key={n.network_id}>
                  <td><Link className="lnk" href={`/explorer#${n.network_id}`}>{n.network_id}</Link></td>
                  <td>{n.size}</td>
                  <td style={{ color: riskColor(n.risk) }}>{n.risk.toFixed(1)}</td>
                  <td>{n.coordination === null ? "n/a" : `${n.coordination.toFixed(0)}%`}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <div className="card">
          <div className="lbl">Top accounts by risk</div>
          <table>
            <thead><tr><th>Account</th><th>Risk</th></tr></thead>
            <tbody>
              {data.top_accounts.map((a) => (
                <tr key={a.account_id}>
                  <td>{a.account_id}</td>
                  <td style={{ color: riskColor(a.risk) }}>{a.risk.toFixed(1)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      <p className="mute small">{data.note}</p>
    </main>
  );
}
