"use client";
import { useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useAnalysis } from "@/components/AnalysisContext";
import { API, api, msg, type Overview } from "@/lib/api";
import { DAY_MS, fmtDay, fmtDateRange, inrShort } from "@/lib/format";
import { HIGH, REVIEW, riskColor } from "@/lib/risk";

type Net = Overview["top_networks"][number];

function band(risk: number): { label: string; cls: string } {
  if (risk >= HIGH) return { label: "High priority", cls: "high" };
  if (risk >= REVIEW) return { label: "Needs review", cls: "review" };
  return { label: "Watch", cls: "watch" };
}

function Spark({ net, first, last }: { net: Net; first: string | null; last: string | null }) {
  const bars = useMemo(() => {
    if (!first || !last) return [];
    const t0 = new Date(first).setUTCHours(0, 0, 0, 0);
    const total = Math.max(1, Math.round((new Date(last).getTime() - t0) / DAY_MS) + 1);
    const max = Math.max(1, ...net.active_days.map((d) => d.count));
    return net.active_days.map((d) => {
      const off = Math.round((new Date(`${d.date}T00:00:00Z`).getTime() - t0) / DAY_MS);
      return { left: (off / total) * 100, width: Math.max(1.2, 100 / total - 0.6), height: Math.max(9, (d.count / max) * 100) };
    });
  }, [net, first, last]);
  return (
    <div>
      <div className="spark" style={{ color: riskColor(net.risk) }}>
        {bars.map((b, i) => (
          <i key={i} style={{ left: `${b.left}%`, width: `${b.width}%`, height: `${b.height}%` }} />
        ))}
      </div>
      <div className="sparklabels"><span>{fmtDay(first)}</span><span>{fmtDay(last)}</span></div>
    </div>
  );
}

export default function ReviewQueuePage() {
  const { current, loading, error, select, reload } = useAnalysis();
  const aid = current?.analysis_id ?? null;
  const router = useRouter();
  const fileRef = useRef<HTMLInputElement>(null);
  const [data, setData] = useState<Overview | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    setData(null); setErr(null);
    if (!aid) return;
    let alive = true;
    api.overview(aid)
      .then((d) => alive && setData(d))
      .catch((e) => alive && setErr(msg(e)));
    return () => { alive = false; };
  }, [aid]);

  const onFile = async (f: File | undefined) => {
    if (!f) return;
    setBusy(true); setErr(null);
    try {
      const { dataset_id } = await api.upload(f);
      const done = await api.runAnalysis(dataset_id);
      select(done.analysis_id);
      reload();
    } catch (e) {
      setErr(msg(e));
    } finally {
      setBusy(false);
      if (fileRef.current) fileRef.current.value = "";
    }
  };

  if (error) return <main className="page"><p className="err">Cannot reach the API at {API}: {error}. Start it with <code>./run.sh api</code> in the repo root.</p></main>;
  if (loading) return <main className="page"><p className="mute">Loading analyses…</p></main>;
  if (!current) return (
    <main className="page">
      <h1>No analyses yet</h1>
      <p className="mute">Upload a transaction CSV to create the first review queue.</p>
      <input ref={fileRef} type="file" accept=".csv" hidden onChange={(e) => onFile(e.target.files?.[0])} />
      <button className="btn-primary" disabled={busy} onClick={() => fileRef.current?.click()}>Upload transactions</button>
    </main>
  );
  if (err) return <main className="page"><p className="err">{err}</p></main>;
  if (!data) return <main className="page"><p className="mute">Loading review queue…</p></main>;

  const nets = data.top_networks;
  const n = nets.length;
  const heading = n === 1 ? "1 network is waiting for review" : `${n} networks are waiting for review`;
  const subline = `${data.transactions.toLocaleString("en-IN")} transfers, ${data.accounts.toLocaleString("en-IN")} accounts, ${inrShort(data.total_volume)} moved between ${fmtDateRange(data.first_tx, data.last_tx)}`;
  const histMax = Math.max(1, ...data.risk_histogram.map((b) => b.accounts));
  const mid = Math.max(0, data.review_accounts - data.high_priority_accounts);
  const top = nets[0];

  return (
    <main className="page">
      <div className="extop">
        <div>
          <h1>{heading}</h1>
          <p className="mute" style={{ margin: "2px 0 0" }}>{subline}</p>
        </div>
        <div>
          <input ref={fileRef} type="file" accept=".csv" hidden onChange={(e) => onFile(e.target.files?.[0])} />
          <button className="btn-primary" disabled={busy} onClick={() => fileRef.current?.click()}>
            {busy ? "Uploading & analysing…" : "Upload transactions"}
          </button>
        </div>
      </div>
      {err && <p className="err">{err}</p>}

      <section className="card" style={{ padding: "14px 6px 8px", marginTop: 16 }}>
        <div className="qwrap">
          <div className="qhead">
            <span>Risk</span><span>Network</span>
            <span className="r">Moved inside</span><span className="r">Stays inside</span>
            <span>Active days</span><span>Priority</span>
          </div>
          {nets.map((net) => {
            const b = band(net.risk);
            return (
              <div key={net.network_id} className="qrow" onClick={() => router.push(`/explorer#${net.network_id}`)} title={`Review ${net.network_id}`}>
                <span className="risk" style={{ color: riskColor(net.risk) }}>{Math.round(net.risk)}</span>
                <span>
                  <span className="nid">{net.network_id}</span>
                  <div className="sub">{net.size} accounts, {net.internal_transfers} transfers between them</div>
                </span>
                <span className="r">{net.internal_volume !== null ? inrShort(net.internal_volume) : "—"}</span>
                <span className="r">{net.coordination !== null ? `${Math.round(net.coordination)}%` : "—"}</span>
                <Spark net={net} first={data.first_tx} last={data.last_tx} />
                <span><span className={`pill ${b.cls}`}>{b.label}</span></span>
              </div>
            );
          })}
          {!nets.length && <p className="mute pad">No networks detected in this analysis.</p>}
        </div>
      </section>

      <div className="cols">
        <section className="card">
          <h2>Where accounts score</h2>
          <p className="mute small" style={{ marginTop: 0 }}>Account count by risk score, 0 to 100</p>
          <div className="hist">
            {data.risk_histogram.map((b, i) => {
              const color = i >= 7 ? "#b02a2e" : i >= 5 ? "#b45309" : "#64748b";
              return (
                <div className="col" key={b.range}>
                  <div className="cnt" style={{ color }}>{b.accounts}</div>
                  <div className="bar2" style={{ height: `${(100 * b.accounts) / histMax}%`, background: color, minHeight: b.accounts ? 3 : 0 }} />
                </div>
              );
            })}
          </div>
          <div className="histlabels">
            {data.risk_histogram.map((_, i) => <span key={i}>{i * 10}</span>)}
          </div>
        </section>

        <section className="card">
          <h2>What needs attention</h2>
          <p style={{ margin: "10px 0" }}>
            <b style={{ color: "#b02a2e", fontSize: 24 }}>{data.high_priority_accounts}</b>{" "}
            <span>accounts score {HIGH} or more</span>
          </p>
          <p style={{ margin: "10px 0" }}>
            <b style={{ color: "#b45309", fontSize: 24 }}>{mid}</b>{" "}
            <span>accounts score {REVIEW} to {HIGH - 1}</span>
          </p>
          {top && (
            <p className="mute" style={{ marginTop: 18 }}>
              Start with <Link className="lnk" href={`/explorer#${top.network_id}`}>{top.network_id}</Link>.
              It has the highest score{top.size <= 6 ? " and is small enough to check by hand" : ""}.
            </p>
          )}
          <p className="mute small">{data.note}</p>
        </section>
      </div>
    </main>
  );
}
