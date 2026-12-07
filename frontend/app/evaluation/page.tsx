"use client";
import { useEffect, useMemo, useState } from "react";
import { evalApi, msg, type EvalResult, type EvalRun } from "@/lib/api";

const COLS = [
  { key: "pr_auc", label: "PR-AUC", bar: true, lower: false, dp: 3 },
  { key: "precision@budget", label: "Precision", bar: true, lower: false, dp: 3 },
  { key: "recall@budget", label: "Recall", bar: true, lower: false, dp: 3 },
  { key: "f1@budget", label: "F1", bar: false, lower: false, dp: 3 },
  { key: "fpr@budget", label: "False-positive rate", bar: false, lower: true, dp: 4 },
] as const;

const fmt = (v: number | null | undefined, dp: number) => (v === null || v === undefined ? "n/a" : v.toFixed(dp));
const pct = (v: number) => `${Math.round(v * 100)}%`;
const RING_PREVIEW = 12;

function Stat({ label, value, sub }: { label: string; value: string; sub?: string }) {
  return (
    <div className="card">
      <div className="lbl">{label}</div>
      <div className="stat">{value}</div>
      {sub && <div className="mute small">{sub}</div>}
    </div>
  );
}

function chainText(r: EvalResult["results"]): string {
  const p = r.chain_params;
  const chain =
    p && typeof p === "object"
      ? `chain window ${(p.window_s ?? 0) / 3600}h, min ratio ${p.min_ratio}, min amount ${Number(p.min_amount).toLocaleString("en-IN")}`
      : p ? String(p) : null;
  const pt = r.pt_window_s ? `pass-through window ${r.pt_window_s / 3600}h` : null;
  return [chain ? `Parameters: ${chain}` : null, pt].filter(Boolean).join(" · ");
}

export default function EvaluationPage() {
  const [runs, setRuns] = useState<EvalRun[] | null>(null);
  const [name, setName] = useState<string | null>(null);
  const [data, setData] = useState<EvalResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [showAll, setShowAll] = useState(false);

  useEffect(() => {
    let alive = true;
    evalApi.runs()
      .then((r) => { if (!alive) return; setRuns(r); setName(r[0]?.name ?? null); })
      .catch((e) => alive && setError(msg(e)));
    return () => { alive = false; };
  }, []);

  useEffect(() => {
    setData(null); setShowAll(false);
    if (!name) return;
    setError(null);
    let alive = true;
    evalApi.run(name).then((d) => alive && setData(d)).catch((e) => alive && setError(msg(e)));
    return () => { alive = false; };
  }, [name]);

  const r = data?.results;
  const rows = useMemo(() => (r ? Object.entries(r.account_level) : []), [r]);
  const best = useMemo(() => {
    const out: Record<string, number> = {};
    for (const c of COLS) {
      const vals = rows.map(([, m]) => m[c.key]).filter((v): v is number => typeof v === "number");
      if (vals.length) out[c.key] = c.lower ? Math.min(...vals) : Math.max(...vals);
    }
    return out;
  }, [rows]);
  const nl = r?.network_level;
  const rings = nl ? Object.entries(nl.per_ring ?? {}) : [];
  const flagged = rows[0]?.[1].flagged ?? null;

  return (
    <main className="page">
      <div className="extop">
        <div>
          <h1>Model evaluation</h1>
          <p className="mute" style={{ margin: "2px 0 0" }}>
            How each method ranks accounts against planted ground truth at a fixed alert budget. Labels are used only here, never by the detector.
          </p>
        </div>
        <select value={name ?? ""} onChange={(e) => setName(e.target.value)} disabled={!runs?.length}>
          {!runs?.length && <option value="">no results</option>}
          {runs?.map((x) => <option key={x.name} value={x.name}>{x.label} · {x.name}</option>)}
        </select>
      </div>

      {error && <p className="err">{error}</p>}
      {runs && !runs.length && !error && (
        <p className="mute">No evaluation results found. Run <code>./run.sh eval</code> to create <code>experiments/results.json</code>.</p>
      )}
      {name && !data && !error && <p className="mute">Loading…</p>}

      {data && r && (
        <>
          <p className="mute small">
            {r.data} · file <code>{data.name}</code>
            {data.modified ? ` · updated ${data.modified.slice(0, 16).replace("T", " ")} UTC` : ""}
          </p>
          <div className="grid">
            <Stat label="Accounts scored" value={r.n_accounts?.toLocaleString("en-IN") ?? "n/a"} />
            <Stat label="Planted mule accounts" value={r.n_planted_mules?.toLocaleString("en-IN") ?? "n/a"} />
            <Stat label="Alert budget" value={r.alert_budget != null ? pct(r.alert_budget) : "n/a"} sub={flagged ? `top ${flagged} accounts flagged` : undefined} />
            <Stat label="Pipeline time" value={r.pipeline_seconds != null ? `${r.pipeline_seconds} s` : "n/a"} />
          </div>
          {chainText(r) && <p className="mute small">{chainText(r)}</p>}

          <section className="card" style={{ marginTop: 14, overflow: "auto" }}>
            <h2>Account-level comparison</h2>
            <p className="mute small" style={{ marginTop: 0 }}>
              Each method ranks every account and the top {flagged ?? "N"} are flagged. The best value in each column is highlighted.
            </p>
            <table>
              <thead>
                <tr><th>Method</th>{COLS.map((c) => <th key={c.key}>{c.label}</th>)}<th>Correct of flagged</th></tr>
              </thead>
              <tbody>
                {rows.map(([method, m]) => (
                  <tr key={method} className={method.startsWith("ablation") ? "abl" : ""}>
                    <td>{method}</td>
                    {COLS.map((c) => {
                      const v = m[c.key];
                      const isBest = typeof v === "number" && v === best[c.key];
                      return (
                        <td key={c.key} className={isBest ? "best" : ""}>
                          <div className="mcell">
                            <span>{fmt(v, c.dp)}</span>
                            {c.bar && typeof v === "number" && (
                              <span className="mbar2"><i style={{ width: `${Math.max(0, Math.min(1, v)) * 100}%` }} /></span>
                            )}
                          </div>
                        </td>
                      );
                    })}
                    <td>{m.tp ?? "n/a"} of {m.flagged ?? "n/a"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            <p className="mute small" style={{ marginBottom: 0 }}>
              Precision, recall, F1 and false-positive rate are measured at the alert budget; PR-AUC over the whole ranking. For false-positive rate, lower is better.
            </p>
          </section>

          {nl && (
            <section className="card" style={{ marginTop: 14 }}>
              <h2>Network-level results</h2>
              <div className="tiles">
                <div className="tile"><div className="k">Ring recall (≥50% covered)</div><div className="v">{fmt(nl["network_recall@50%coverage"], 2)}</div></div>
                <div className="tile"><div className="k">Mean best Jaccard</div><div className="v">{fmt(nl.mean_best_jaccard, 2)}</div></div>
                <div className="tile"><div className="k">Networks detected</div><div className="v">{nl.n_networks ?? "n/a"}</div></div>
                <div className="tile"><div className="k">Mean network purity</div><div className="v">{fmt(nl.mean_network_purity, 2)}</div></div>
              </div>
              {rings.length > 0 && (
                <>
                  <table>
                    <thead><tr><th>Planted ring</th><th>Best-matching network</th><th>Ring covered</th><th>Jaccard</th></tr></thead>
                    <tbody>
                      {(showAll ? rings : rings.slice(0, RING_PREVIEW)).map(([ring, v]) => (
                        <tr key={ring}>
                          <td>{ring}</td>
                          <td>{v.network ?? "none"}</td>
                          <td>{v.coverage === null ? "n/a" : pct(v.coverage)}</td>
                          <td>{fmt(v.best_jaccard, 3)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                  {rings.length > RING_PREVIEW && (
                    <p className="mute small" style={{ marginBottom: 0 }}>
                      Showing {showAll ? rings.length : RING_PREVIEW} of {rings.length} rings ·{" "}
                      <button className="lnk" style={{ border: 0, background: "none", padding: 0 }} onClick={() => setShowAll((v) => !v)}>
                        {showAll ? "show fewer" : "show all"}
                      </button>
                    </p>
                  )}
                </>
              )}
            </section>
          )}

          <section className="card" style={{ marginTop: 14 }}>
            <h2>Read before quoting these numbers</h2>
            <ul className="mute">{data.caveats.map((c) => <li key={c}>{c}</li>)}</ul>
            <p className="mute small" style={{ marginBottom: 0 }}>
              Refresh with <code>./run.sh eval</code>. For AMLSim:{" "}
              <code>python -m intelligence.evaluation.run --data datasets/processed/amlsim_v1 --out experiments/results_amlsim.json</code>
            </p>
          </section>
        </>
      )}
    </main>
  );
}
