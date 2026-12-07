"use client";
import { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { useAnalysis } from "@/components/AnalysisContext";
import GraphView, { type GEdge, type GNode } from "@/components/GraphView";
import {
  api, msg, routeApi,
  type NetworkSummary, type RouteExpansion, type RouteGraph, type RouteResult,
} from "@/lib/api";
import { fmtDayTime, inrShort } from "@/lib/format";
import { HIGH, REVIEW, inr, riskColor } from "@/lib/risk";

const TOP = "__top__";
const COMP_LABEL: Record<string, string> = {
  intermediary_risk: "Intermediary accounts look risky",
  chain: "Layered through intermediaries",
  passthrough: "Quickly passed on",
  dwell: "Very little time held",
  structure: "Key accounts in the flow",
  conservation: "Passes on almost everything",
  amount: "Large amount",
};
/* Outcome only — no workings shown to customers. */
const signalWord = (s: number) => (s >= 70 ? "Strong signal" : s >= 50 ? "Moderate signal" : s >= 25 ? "Some signal" : "No signal");
const GRAY = "#7d8ca8";
const nodeOf = (id: string, risk: number | null, comm: number | null = null): GNode => ({
  id, ext: false, comm, risk: risk ?? 0, label: id.slice(-5),
  rcolor: risk === null ? GRAY : riskColor(risk), size: 24 + (risk ?? 0) / 3.5,
});
const edgeOf = (s: string, t: string, count: number, amount: number): GEdge => ({
  id: `${s}>${t}`, source: s, target: t, count, amount, w: 1 + Math.min(4, count / 2), flow: true,
});
const bandCls = (score: number) => (score >= HIGH ? "high" : score >= REVIEW ? "review" : "watch");

export default function RouteTrackerPage() {
  const { current, loading, error } = useAnalysis();
  const aid = current?.analysis_id ?? null;
  const [nets, setNets] = useState<NetworkSummary[]>([]);
  const [scope, setScope] = useState<string>(TOP);
  const [graph, setGraph] = useState<RouteGraph | null>(null);
  const [selMode, setSelMode] = useState<"manual" | "endpoints">("manual");
  const [route, setRoute] = useState<string[]>([]);
  const [lastClicked, setLastClicked] = useState<string | null>(null);
  const [result, setResult] = useState<RouteResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  const resetSelection = useCallback(() => { setRoute([]); setLastClicked(null); setResult(null); setErr(null); }, []);

  useEffect(() => {
    setNets([]); setScope(TOP); setGraph(null); resetSelection();
    if (!aid) return;
    let alive = true;
    api.networks(aid)
      .then((list) => {
        if (!alive) return;
        setNets(list);
        if (list[0]) setScope(list[0].network_id);
      })
      .catch(() => alive && setNets([]));
    return () => { alive = false; };
  }, [aid, resetSelection]);

  useEffect(() => {
    if (!aid) return;
    let alive = true;
    setBusy(true);
    routeApi.graph(aid, scope === TOP ? null : scope)
      .then((g) => alive && setGraph(g))
      .catch((e) => alive && setErr(msg(e)))
      .finally(() => alive && setBusy(false));
    return () => { alive = false; };
  }, [aid, scope]);

  const gnodes = useMemo<GNode[]>(() => (graph?.nodes ?? []).map((n) => nodeOf(n.account_id, n.risk, n.community)), [graph]);
  const gedges = useMemo<GEdge[]>(() => (graph?.edges ?? []).map((e) => edgeOf(e.source, e.target, e.count, e.amount)), [graph]);
  const riskOf = useMemo(() => new Map((graph?.nodes ?? []).map((n) => [n.account_id, n.risk])), [graph]);
  const highlightRoute = result?.resolved_path ?? route;

  const onNode = (id: string | null) => {
    if (!id) return; // background tap: keep building the route
    setLastClicked(id); setResult(null); setErr(null);
    if (selMode === "endpoints") {
      setRoute((r) => (r.length >= 2 ? [id] : [...r, id]));
    } else {
      setRoute((r) => (r.includes(id) ? r.filter((x) => x !== id) : [...r, id]));
    }
  };

  const track = async () => {
    if (!aid || route.length < 2) return;
    setBusy(true); setErr(null);
    try {
      const out = selMode === "endpoints"
        ? await routeApi.track({ analysis_id: aid, source: route[0], destination: route[1] })
        : await routeApi.track({ analysis_id: aid, path: route });
      setResult(out);
    } catch (e) {
      setErr(msg(e)); setResult(null);
    } finally { setBusy(false); }
  };

  const extendWith = (acct: string, where: "before" | "after") => {
    const base = selMode === "manual" && route.length >= 2 ? route : (result?.resolved_path ?? route);
    setSelMode("manual");
    setRoute(where === "before" ? [acct, ...base] : [...base, acct]);
    setResult(null); setErr(null);
  };

  if (error) return <main className="page"><p className="err">Cannot reach the API: {error}. Start it with <code>./run.sh api</code>.</p></main>;
  if (loading) return <main className="page"><p className="mute">Loading analyses…</p></main>;
  if (!aid) return (
    <main className="page">
      <h1>No analysis yet</h1>
      <p className="mute">Upload and analyse a transaction CSV first — every node on the tracker graph is a bank account from that analysis.</p>
      <Link className="btn-primary lnk" href="/" style={{ padding: "8px 14px", borderRadius: 6, color: "#fff", textDecoration: "none" }}>Go to review queue</Link>
    </main>
  );

  const pred = result?.prediction;
  const ready = selMode === "manual" ? route.length >= 2 : route.length === 2;

  return (
    <main className="page">
      <h1>Route tracker</h1>
      <p className="mute" style={{ marginTop: 2, maxWidth: 820 }}>
        A scammer rarely receives scammed money directly — it hops through other people&apos;s bank accounts
        (mules) first. Every node here is a bank account, <b>not necessarily the scammer&apos;s</b>. Click a
        route on the graph (or pick source → destination), press <b>Track route</b>, and the model follows
        the funds hop by hop — including where they came from before your first account and where they went
        after your last one.
      </p>

      <div className="row" style={{ margin: "12px 0" }}>
        <select value={scope} onChange={(e) => { setScope(e.target.value); resetSelection(); }} aria-label="Graph scope">
          {nets.map((n) => <option key={n.network_id} value={n.network_id}>{n.network_id} · risk {Math.round(n.risk)} · {n.size} accounts</option>)}
          <option value={TOP}>Top-risk accounts{graph ? ` (showing ${graph.nodes.length} of ${graph.total_accounts})` : ""}</option>
        </select>
        {graph?.truncated && <span className="badge">graph truncated to highest-risk accounts</span>}
        {busy && <span className="mute small">Working…</span>}
      </div>
      {err && <p className="err">{err}</p>}

      <div className="graphview" style={{ height: 560 }}>
        <section className="graph">
          <div className="toolbar">
            <span className="legend" style={{ background: "#fff", border: "1px solid var(--line)", borderRadius: 6, padding: "5px 10px" }}>
              Node colour = risk level · numbered ring = your route · red edge = route hop
            </span>
          </div>
          <GraphView nodes={gnodes} edges={gedges} resetKey={`${aid}:${scope}`}
            selected={lastClicked} onSelect={onNode} mode="risk" highlight={[]} route={highlightRoute} />
        </section>

        <section className="gside">
          <h2 className="lbl" style={{ marginTop: 0 }}>1 · Build the route</h2>
          <div className="seg" style={{ width: "fit-content" }} role="group" aria-label="Selection mode">
            <button className={selMode === "manual" ? "on" : ""} onClick={() => { setSelMode("manual"); resetSelection(); }}>Click in order</button>
            <button className={selMode === "endpoints" ? "on" : ""} onClick={() => { setSelMode("endpoints"); resetSelection(); }}>Source → destination</button>
          </div>
          <p className="mute small">
            {selMode === "manual"
              ? "Click accounts in the order the money moved. Click again to remove one. Gaps are bridged through observed transfers if TRACE can find them."
              : "Click the first account the money left, then the account you want to trace it to — the model finds the observed path between them."}
          </p>

          <h2 className="lbl">2 · Selected route</h2>
          {route.length ? (
            <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
              {route.map((a, i) => (
                <div key={a} className="row" style={{ justifyContent: "space-between" }}>
                  <span>
                    <span className="badge on">{i + 1}</span> <b>{a}</b>
                    <span className="mute small"> · risk {Math.round(riskOf.get(a) ?? 0)}</span>
                    {i + 1 < route.length && <span className="mute"> →</span>}
                  </span>
                  <button className="btn" style={{ padding: "2px 8px" }} onClick={() => { setRoute(route.filter((x) => x !== a)); setResult(null); }} aria-label={`Remove ${a}`}>×</button>
                </div>
              ))}
            </div>
          ) : <p className="mute small">No accounts selected yet — click nodes on the graph.</p>}

          <div className="row" style={{ marginTop: 14 }}>
            <button className="btn-primary" disabled={!ready || busy} onClick={track}>Track route</button>
            <button className="btn" disabled={!route.length} onClick={() => setRoute(route.slice(0, -1))}>Undo</button>
            <button className="btn" disabled={!route.length} onClick={resetSelection}>Clear</button>
          </div>
          {lastClicked && (
            <p className="mute small" style={{ marginTop: 12 }}>
              Last clicked: <b style={{ color: "var(--text)" }}>{lastClicked}</b> · risk {Math.round(riskOf.get(lastClicked) ?? 0)}
              {linkLast(aid, lastClicked)}
            </p>
          )}
          <p className="mute small">
            Intermediaries on a route are usually third-party “mule” accounts — their holders may be victims,
            not the scammer. The score describes the <i>route pattern</i>, not anyone&apos;s guilt.
          </p>
          <p className="mute small">
            Don&apos;t have a real analysis handy? Try the <Link className="lnk" href="/simulate">Simulator</Link> to
            build a synthetic route first.
          </p>
        </section>
      </div>

      {result && pred && (
        <>
          <section className="card" style={{ padding: 18, marginTop: 16 }}>
            <div className="row" style={{ justifyContent: "space-between", alignItems: "flex-start" }}>
              <div>
                <div className="lbl">Tracked route prediction</div>
                <div className="row" style={{ alignItems: "baseline", gap: 12 }}>
                  <span className="bignum" style={{ color: riskColor(pred.score) }}>{Math.round(pred.score)}</span>
                  <span className="mute">/ 100</span>
                  <span className={`pill ${bandCls(pred.score)}`}>{pred.band}</span>
                </div>
                <p style={{ margin: "6px 0 0", maxWidth: 620 }}>{pred.verdict}</p>
                <p className="mute small" style={{ margin: "4px 0 0" }}>
                  Resolution: {result.resolution} · {result.metrics.observed_hops}/{result.metrics.route_hops} hops observed
                  {result.metrics.span_hours !== null && <> · spans {result.metrics.span_hours}h</>}
                  {result.metrics.median_dwell_hours !== null && <> · typically held {result.metrics.median_dwell_hours}h before forwarding</>}
                </p>
              </div>
              <div className="tiles" style={{ margin: 0, minWidth: 240 }}>
                <div className="tile"><div className="k">Route volume (first hop)</div><div className="v" style={{ fontSize: 17 }}>{inrShort(result.metrics.route_volume)}</div></div>
                <div className="tile"><div className="k">Reaches end account</div><div className="v" style={{ fontSize: 17 }}>{inrShort(result.metrics.delivered_to_destination)}</div></div>
                <div className="tile"><div className="k">Kept by intermediaries</div><div className="v" style={{ fontSize: 17 }}>{inrShort(result.metrics.retained_by_intermediaries)}</div></div>
                <div className="tile"><div className="k">Longest linked chain</div><div className="v" style={{ fontSize: 17 }}>{result.metrics.longest_chain_hops} hops</div></div>
              </div>
            </div>
            <div className="sim-gauge"><i style={{ left: `${pred.score}%` }} /></div>
            <div className="row" style={{ justifyContent: "space-between" }}>
              <span className="mute small">Low</span><span className="mute small">Needs review</span><span className="mute small">High priority</span>
            </div>
            <div style={{ marginTop: 10, overflowX: "auto" }}>
              <div className="row" style={{ flexWrap: "nowrap", minWidth: "min-content" }}>
                {result.accounts.map((a, i) => (
                  <span key={`${a.account_id}-${i}`} className="row" style={{ flexWrap: "nowrap" }}>
                    <span className="badge" style={{ borderColor: riskColor(a.risk), color: "var(--text)", padding: "6px 10px" }}>
                      <b>{i + 1} · {a.account_id}</b> <span style={{ color: riskColor(a.risk) }}>{Math.round(a.risk)}</span>
                      <span className="mute small" style={{ display: "block" }}>{a.role}</span>
                    </span>
                    {i + 1 < result.accounts.length && (
                      <span className="mute small" style={{ whiteSpace: "nowrap" }}>
                        {result.hops[i]?.observed ? <>→ {inrShort(result.hops[i].amount)}</> : <span className="red">→ no observed transfer</span>}
                      </span>
                    )}
                  </span>
                ))}
              </div>
            </div>
            <div style={{ marginTop: 12 }}>
              {Object.entries(pred.components).map(([k, c]) => (
                <div className="comprow" key={k}>
                  <span className="k" style={{ width: 280 }}>{COMP_LABEL[k] ?? k}</span>
                  <span className="bar"><i style={{ width: `${c.score}%`, background: riskColor(c.score) }} /></span>
                  <span className="v" style={{ color: riskColor(c.score), fontWeight: 600 }}>{signalWord(c.score)}</span>
                </div>
              ))}
            </div>
          </section>

          <div className="cols" style={{ marginTop: 14 }}>
            <section className="card" style={{ padding: 18 }}>
              <h2 style={{ marginTop: 0 }}>Hop by hop</h2>
              <table>
                <thead><tr><th>Hop</th><th style={{ textAlign: "right" }}>Transfers</th><th style={{ textAlign: "right" }}>Amount</th><th>Window</th></tr></thead>
                <tbody>
                  {result.hops.map((h, i) => (
                    <tr key={i} style={{ opacity: h.observed ? 1 : 0.55 }}>
                      <td><b>{h.from} → {h.to}</b>{!h.observed && <span className="red small"> · not observed</span>}</td>
                      <td style={{ textAlign: "right" }}>{h.count || "—"}</td>
                      <td style={{ textAlign: "right" }}>{h.amount ? inr(h.amount) : "—"}</td>
                      <td className="mute small">{h.first ? `${fmtDayTime(h.first)} → ${fmtDayTime(h.last ?? h.first)}` : "—"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <h2 style={{ marginTop: 18 }}>Accounts on the route</h2>
              <table>
                <thead><tr><th>#</th><th>Account</th><th style={{ textAlign: "right" }}>In → Out</th><th style={{ textAlign: "right" }}>Kept</th><th style={{ textAlign: "right" }}>Risk</th></tr></thead>
                <tbody>
                  {result.accounts.map((a) => (
                    <tr key={`${a.account_id}-${a.position}`}>
                      <td className="mute">{a.position}</td>
                      <td><b>{a.account_id}</b> <span className="mute small">{a.role}</span></td>
                      <td style={{ textAlign: "right" }}>{a.route_in ? inrShort(a.route_in) : "—"} → {a.route_out ? inrShort(a.route_out) : "—"}</td>
                      <td style={{ textAlign: "right" }}>{a.retained_on_route ? inrShort(a.retained_on_route) : "—"}</td>
                      <td style={{ textAlign: "right", color: riskColor(a.risk), fontWeight: 700 }}>{Math.round(a.risk)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </section>

            <div style={{ display: "grid", gap: 14, alignContent: "start" }}>
              <section className="card" style={{ padding: 18 }}>
                <h2 style={{ marginTop: 0 }}>Why this score</h2>
                <ul style={{ marginBottom: 0 }}>{pred.factors.map((f, i) => <li key={i}>{f}</li>)}</ul>
                <p className="mute small">{result.caveat}</p>
              </section>
              <ExpansionCard title="Before the source — where funds entered" rows={result.upstream} onExtend={(a) => extendWith(a, "before")} empty="No earlier funders found: the selected source is where this trail starts in this data." />
              <ExpansionCard title="After the destination — where funds went next" rows={result.downstream} onExtend={(a) => extendWith(a, "after")} empty="The destination does not forward funds onward in this data — this selection may end at the cash-out point." />
            </div>
          </div>
        </>
      )}
    </main>
  );
}

function linkLast(_aid: string, acct: string) {
  return <> · <Link className="lnk" href={`/accounts/${encodeURIComponent(acct)}`}>open account</Link></>;
}

function ExpansionCard({ title, rows, onExtend, empty }: {
  title: string; rows: RouteExpansion[]; onExtend: (acct: string) => void; empty: string;
}) {
  return (
    <section className="card" style={{ padding: 18 }}>
      <h2 style={{ marginTop: 0 }}>{title}</h2>
      {rows.length ? rows.map((r) => (
        <div className="txrow" key={`${r.account_id}-${r.distance}-${r.via}`}>
          <span>
            <b>{r.account_id}</b> <span className="mute small">{r.distance} step{r.distance > 1 ? "s" : ""} away · via {r.via} · {r.count} tx</span>
          </span>
          <span className="row">
            <span style={{ color: r.risk !== null ? riskColor(r.risk) : undefined, fontWeight: 700 }}>
              {r.risk !== null ? Math.round(r.risk) : "—"}
            </span>
            <span>{inrShort(r.amount)}</span>
            <button className="btn" style={{ padding: "2px 8px" }} onClick={() => onExtend(r.account_id)}>＋ extend route</button>
          </span>
        </div>
      )) : <p className="mute small" style={{ marginBottom: 0 }}>{empty}</p>}
    </section>
  );
}
