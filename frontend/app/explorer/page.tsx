"use client";
import { useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { useAnalysis } from "@/components/AnalysisContext";
import GraphView, { type GEdge, type GNode } from "@/components/GraphView";
import { API, api, msg, type AccountTransactions, type NetworkDetail, type NetworkSummary, type PathHit } from "@/lib/api";
import { HIGH, REVIEW, commColor, inr, riskColor } from "@/lib/risk";

type GraphState = { nodes: GNode[]; edges: GEdge[]; key: string };
type PathState = { from: string; to: string; hits: PathHit[] };
const EMPTY: GraphState = { nodes: [], edges: [], key: "" };
const GRAY = "#7d8ca8";

const nodeOf = (id: string, risk: number | null, ext: boolean, comm: number | null = null): GNode => ({
  id, ext, comm, risk: risk ?? 0, label: id.slice(-5), rcolor: risk === null ? GRAY : riskColor(risk), size: 22 + (risk ?? 0) / 4,
});
const edgeOf = (s: string, t: string, count: number, amount: number, flow = false): GEdge => ({
  id: `${s}>${t}`, source: s, target: t, count, amount, w: 1 + Math.min(4, count / 2), flow,
});

const SvgList = () => (<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round"><path d="M8 6h13M8 12h13M8 18h13M3.5 6h.01M3.5 12h.01M3.5 18h.01" /></svg>);
const SvgSearch = () => (<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round"><circle cx="11" cy="11" r="7" /><path d="M21 21l-4.3-4.3" /></svg>);
const SvgPlus = () => (<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round"><path d="M12 5v14M5 12h14" /></svg>);
const SvgFilter = () => (<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinejoin="round"><path d="M3 5h18l-7 8v5l-4 2v-7z" /></svg>);
const SvgInfo = () => (<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round"><circle cx="12" cy="12" r="9" /><path d="M12 11v5M12 8h.01" /></svg>);
function merge(g: GraphState, addN: GNode[], addE: GEdge[]): GraphState {
  const have = new Set(g.nodes.map((n) => n.id));
  const eids = new Set(g.edges.map((e) => e.id));
  return {
    ...g,
    nodes: [...g.nodes, ...addN.filter((n) => !have.has(n.id) && have.add(n.id))],
    edges: [...g.edges, ...addE.filter((e) => !eids.has(e.id) && eids.add(e.id))],
  };
}

export default function Explorer() {
  const { current } = useAnalysis();
  const aid = current?.analysis_id ?? null;
  const did = current?.dataset_id ?? null;
  const [nets, setNets] = useState<NetworkSummary[]>([]);
  const [nid, setNid] = useState<string | null>(null);
  const [detail, setDetail] = useState<NetworkDetail | null>(null);
  const [graph, setGraph] = useState<GraphState>(EMPTY);
  const [sel, setSel] = useState<string | null>(null);
  const [info, setInfo] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [caseId, setCaseId] = useState<string | null>(null);
  const [mode, setMode] = useState<"risk" | "community">("risk");
  const [pathFrom, setPathFrom] = useState<string | null>(null);
  const [pathRes, setPathRes] = useState<PathState | null>(null);
  const [hl, setHl] = useState<string[]>([]);
  const [acctHist, setAcctHist] = useState<AccountTransactions | null>(null);
  const [tab, setTab] = useState<"tx" | "conn">("tx");
  const [showLegend, setShowLegend] = useState(false);

  const clearPath = useCallback(() => {
    setPathFrom(null); setPathRes(null); setHl([]);
  }, []);

  const open = useCallback(
    async (id: string) => {
      if (!aid) return;
      setNid(id); setSel(null); setInfo(null); setCaseId(null); setBusy(true); setError(null); clearPath();
      try {
        const d = await api.network(aid, id);
        setDetail(d);
        setGraph({
          key: `${aid}:${id}`,
          nodes: d.accounts.map((a) => nodeOf(a.account_id, a.risk, false, a.community)),
          edges: d.edges.map((e) => edgeOf(e.source, e.target, e.count, e.amount, true)),
        });
      } catch (e) {
        setError(msg(e));
      } finally {
        setBusy(false);
      }
    },
    [aid, clearPath],
  );

  useEffect(() => {
    setNets([]); setNid(null); setDetail(null); setGraph(EMPTY); setSel(null); setError(null); setCaseId(null); clearPath();
    if (!aid) return;
    let alive = true;
    api.networks(aid)
      .then((list) => {
        if (!alive) return;
        setNets(list);
        const want = window.location.hash.slice(1);
        if (want && list.some((n) => n.network_id === want)) open(want);
      })
      .catch((e) => alive && setError(msg(e)));
    return () => {
      alive = false;
    };
  }, [aid, open, clearPath]);

  const expand = async (acct: string) => {
    if (!did) return;
    setBusy(true); setInfo(null);
    try {
      const j = await api.neighbors(did, acct, 15);
      setGraph((g) =>
        merge(
          g,
          [...j.out, ...j.in].map((x) => nodeOf(x.account, x.risk, true)),
          [...j.out.map((x) => edgeOf(acct, x.account, x.transfers, x.amount)), ...j.in.map((x) => edgeOf(x.account, acct, x.transfers, x.amount))],
        ),
      );
      setInfo(`Added neighbours of ${acct} (top 15 in/out by amount).`);
    } catch (e) {
      setInfo(`Neo4j: ${msg(e)} (the mirror may still be loading, or this dataset is not mirrored).`);
    } finally {
      setBusy(false);
    }
  };

  const trace = async (from: string, to: string) => {
    if (!did) return;
    setBusy(true); setInfo(null);
    try {
      const j = await api.paths(did, from, to, 4);
      setPathRes({ from, to, hits: j.paths });
      const best = j.paths[0];
      if (!best) {
        setHl([]);
        return;
      }
      setGraph((g) =>
        merge(
          g,
          best.transfers.flatMap((x) => [nodeOf(x.source, null, true), nodeOf(x.target, null, true)]),
          best.transfers.map((x) => edgeOf(x.source, x.target, 1, x.amount)),
        ),
      );
      setHl(best.transfers.map((x) => `${x.source}>${x.target}`));
    } catch (e) {
      setPathRes(null);
      setInfo(`Neo4j: ${msg(e)}`);
    } finally {
      setBusy(false);
    }
  };

  const onSelect = (id: string | null) => {
    if (!id) {
      setPathFrom(null); setSel(null);
      return;
    }
    if (pathFrom && id !== pathFrom) {
      const f = pathFrom;
      setPathFrom(null); setSel(id);
      trace(f, id);
      return;
    }
    if (!pathFrom) setSel(id);
  };

  const openCase = async () => {
    if (!aid || !nid) return;
    try {
      setCaseId((await api.openCase(aid, nid)).id);
    } catch (e) {
      setError(msg(e));
    }
  };

  useEffect(() => {
    setTab("tx");
    setAcctHist(null);
    if (!aid || !sel) return;
    let alive = true;
    api.accountTransactions(aid, sel, 5)
      .then((h) => alive && setAcctHist(h))
      .catch(() => alive && setAcctHist(null));
    return () => { alive = false; };
  }, [aid, sel]);

  const connections = useMemo(() => {
    if (!sel) return [];
    const m = new Map<string, { acct: string; count: number; amount: number; dirs: Set<string> }>();
    for (const e of graph.edges) {
      if (e.source !== sel && e.target !== sel) continue;
      const other = e.source === sel ? e.target : e.source;
      const cur = m.get(other) ?? { acct: other, count: 0, amount: 0, dirs: new Set<string>() };
      cur.count += e.count; cur.amount += e.amount;
      cur.dirs.add(e.source === sel ? "out →" : "← in");
      m.set(other, cur);
    }
    return [...m.values()].sort((a, b) => b.amount - a.amount)
      .map((c) => ({ ...c, dir: [...c.dirs].join(" ") }));
  }, [graph, sel]);

  const communities = useMemo(
    () => [...new Set(graph.nodes.map((n) => n.comm).filter((c): c is number => c !== null))].sort((a, b) => a - b),
    [graph.nodes],
  );
  const card = detail?.accounts.find((a) => a.account_id === sel);
  const ext = sel ? graph.nodes.find((n) => n.id === sel && n.ext) : undefined;
  const risk = card?.risk ?? ext?.risk ?? 0;
  const best = pathRes?.hits[0];

  return (
    <div className="ex">
      <nav className="rail" aria-label="Explorer tools">
        <button title="Networks list" onClick={() => document.getElementById("net-list")?.scrollIntoView({ behavior: "smooth", block: "start" })}><SvgList /></button>
        <Link href="/accounts" title="Account search"><SvgSearch /></Link>
        <button title="Expand neighbours of selected account" disabled={!sel || busy} onClick={() => sel && expand(sel)}><SvgPlus /></button>
        <button title="Toggle risk / community colouring" className={mode === "community" ? "on" : ""} onClick={() => setMode((m) => (m === "risk" ? "community" : "risk"))}><SvgFilter /></button>
        <button title="Legend and caveat" className={showLegend ? "on" : ""} onClick={() => setShowLegend((v) => !v)}><SvgInfo /></button>
      </nav>
      <aside id="net-list">
        <h2 className="lbl">Detected networks</h2>
        {!current && <p className="mute">No analysis selected.</p>}
        {error && <p className="err">{error}</p>}
        {nets.map((n) => (
          <div key={n.network_id} className={`net${n.network_id === nid ? " on" : ""}`} onClick={() => open(n.network_id)}>
            <b>{n.network_id}</b> <span className="badge">{n.member_count} accounts</span>
            <br />
            risk <b style={{ color: riskColor(n.risk) }}>{n.risk.toFixed(1)}</b> · coordination {n.coordination.toFixed(0)}
          </div>
        ))}
        <p className="mute small">Analyst-support tool. Scores rank accounts for review and are not findings of wrongdoing.</p>
      </aside>

      <section className="graph">
        {!detail && <p className="mute pad">{busy ? "Loading network…" : "Select a network."}</p>}
        {detail && (
          <div className="toolbar">
            {(hl.length > 0 || pathFrom) && <button onClick={clearPath}>Clear path</button>}
            {pathFrom && <span className="legend">Click the target account for the path from {pathFrom}</span>}
            {mode === "community" && (
              <span className="legend">
                {communities.map((c) => (
                  <span key={c} style={{ marginRight: 8 }}>
                    <span className="sw" style={{ background: commColor(c) }} />
                    {c}
                  </span>
                ))}
                <span className="sw" style={{ background: GRAY }} />n/a
              </span>
            )}
          </div>
        )}
        <div className="seg">
          <button className={mode === "risk" ? "on" : ""} onClick={() => setMode("risk")}>Risk</button>
          <button className={mode === "community" ? "on" : ""} onClick={() => setMode("community")}>Community</button>
        </div>
        {showLegend && (
          <div className="legendbox">
            <div className="lbl" style={{ marginTop: 0 }}>Legend</div>
            <div><span className="sw" style={{ background: riskColor(80) }} />High risk (≥{HIGH})</div>
            <div><span className="sw" style={{ background: riskColor(60) }} />Needs review (≥{REVIEW})</div>
            <div><span className="sw" style={{ background: riskColor(10) }} />Watch (&lt;{REVIEW})</div>
            <div><span className="sw" style={{ background: GRAY }} />Outside the network</div>
            <p className="mute small">Hexagons are accounts; thick red edges are transfers inside the detected network. Observed patterns only — not proof of wrongdoing.</p>
          </div>
        )}
        <GraphView nodes={graph.nodes} edges={graph.edges} resetKey={graph.key} selected={sel} onSelect={onSelect} mode={mode} highlight={hl} />
      </section>

      <section className="side">
        <h2 className="lbl">Details</h2>
        {!detail && <p className="mute">Select a network, then an account.</p>}
        {detail && !sel && (
          <>
            <div className="sumhead"><span className="ico">▦</span><b>Network Summary</b></div>
            <div style={{ marginTop: 8 }}>
              <div className="field"><span className="k">Label</span><b>{detail.network_id}</b></div>
              <div className="field"><span className="k">Accounts</span><span>{detail.size}</span></div>
              <div className="field"><span className="k">Risk</span><b style={{ color: riskColor(detail.risk) }}>{detail.risk.toFixed(1)}</b></div>
              <div className="field"><span className="k">Coordination</span><span>{detail.coordination.toFixed(0)}%</span></div>
            </div>
            <div className="minicards">
              <div className="minicard"><div className="k">Members</div><div className="v">{detail.accounts.length} in network</div><div className="mbar"><i style={{ width: `${Math.min(100, detail.coordination)}%` }} /></div></div>
              <div className="minicard"><div className="k">Internal volume</div><div className="v" style={{ fontSize: 12.5 }}>{inr(detail.internal_volume)}</div></div>
            </div>
            <p>{detail.caveat}</p>
            <button className="btn" onClick={openCase}>Open case + report</button>
            {caseId && (
              <p className="mute small">
                Case <code>{caseId.slice(0, 8)}</code> opened ·{" "}
                <Link className="lnk" href={`/investigations/${caseId}`}>workspace</Link> ·{" "}
                <a className="lnk" href={`${API}/api/cases/${caseId}/report?format=md`} target="_blank" rel="noreferrer">report</a>
              </p>
            )}
          </>
        )}
        {sel && (
          <>
            <div className="sumhead"><span className="ico">▦</span><b>Account Summary</b></div>
            <div style={{ marginTop: 8 }}>
              <div className="field"><span className="k">Label</span><b>{sel}</b></div>
              <div className="field"><span className="k">Risk</span><span><b style={{ color: riskColor(risk) }}>{risk.toFixed(1)}</b> <span className="mute">({risk >= HIGH ? "high priority" : risk >= REVIEW ? "needs review" : "watch"})</span></span></div>
              <div className="field"><span className="k">Community</span><span>{card?.community ?? graph.nodes.find((n) => n.id === sel)?.comm ?? "n/a"}</span></div>
            </div>
            <div className="minicards">
              <div className="minicard">
                <div className="k">Transfers in | out</div>
                <div className="v"><span className="hot">{acctHist?.totals.incoming_count ?? "—"}</span> | {acctHist?.totals.outgoing_count ?? "—"}</div>
                <div className="mbar"><i style={{ width: `${acctHist && acctHist.totals.incoming_count + acctHist.totals.outgoing_count ? (100 * acctHist.totals.incoming_count) / (acctHist.totals.incoming_count + acctHist.totals.outgoing_count) : 0}%` }} /></div>
              </div>
              <div className="minicard">
                <div className="k">Volume in | out</div>
                <div className="v" style={{ fontSize: 12.5 }}><span className="hot">{acctHist ? inr(acctHist.totals.incoming_volume) : "—"}</span> | {acctHist ? inr(acctHist.totals.outgoing_volume) : "—"}</div>
                <div className="mbar"><i style={{ width: `${acctHist && acctHist.totals.incoming_volume + acctHist.totals.outgoing_volume ? (100 * acctHist.totals.incoming_volume) / (acctHist.totals.incoming_volume + acctHist.totals.outgoing_volume) : 0}%` }} /></div>
              </div>
            </div>
            {ext && <p className="mute">Outside the detected network (added from Neo4j).</p>}
            {card && (
              <>
                <h2 className="lbl">Why flagged</h2>
                <ul>
                  {card.factors.length ? card.factors.map((f) => <li key={f}>{f}</li>) : <li className="mute">No single dominant factor</li>}
                </ul>
                <h2 className="lbl">Score components</h2>
                {(["Sg", "Sb", "St", "Sf"] as const).map((k) => (
                  <div key={k}>
                    {k}: {card.components[k].score} <span className="mute">(contributes {card.components[k].weighted})</span>
                  </div>
                ))}
                <h2 className="lbl">Chain evidence (tx ids)</h2>
                <code>{card.chain_evidence_tx_ids.join(", ") || "—"}</code>
              </>
            )}
            <div className="tabs">
              <button className={tab === "tx" ? "on" : ""} onClick={() => setTab("tx")}>Transactions</button>
              <button className={tab === "conn" ? "on" : ""} onClick={() => setTab("conn")}>Connections</button>
            </div>
            {tab === "tx" ? (
              acctHist ? (
                acctHist.transactions.length ? acctHist.transactions.map((t) => (
                  <div className="txrow" key={t.transaction_id}>
                    <span><span className="dot" />{(t.timestamp ?? "").replace("T", " ").slice(0, 19)} <span className="mute">{t.source}→{t.destination}</span></span>
                    <b>{inr(t.amount)}</b>
                  </div>
                )) : <p className="mute small">No transactions recorded.</p>
              ) : <p className="mute small">Loading transactions…</p>
            ) : (
              connections.length ? connections.map((c) => (
                <div className="txrow" key={c.acct}>
                  <span><b>{c.acct}</b> <span className="mute">{c.dir} · {c.count} tx</span></span>
                  <b>{inr(c.amount)}</b>
                </div>
              )) : <p className="mute small">No connections in the current graph. Use Expand neighbours to load more.</p>
            )}
            <p>
              <button className="btn" disabled={busy} onClick={() => expand(sel)}>Expand neighbours</button>{" "}
              <button className="btn" disabled={busy} onClick={() => { setPathFrom(sel); setInfo(null); }}>Trace path from here</button>{" "}
              <Link className="lnk" href={`/accounts/${encodeURIComponent(sel)}`}>Account Intelligence →</Link>
            </p>
            {info && <p className="mute small">{info}</p>}
          </>
        )}
        {pathRes && (
          <>
            <h2 className="lbl">Path {pathRes.from} → {pathRes.to}</h2>
            {!best ? (
              <p className="mute">No time-ordered path within 4 hops.</p>
            ) : (
              <>
                <div className="mute">{pathRes.hits.length} path(s) · shortest {best.hops} hops, {best.total_hours.toFixed(1)}h</div>
                <ul>
                  {best.transfers.map((x) => (
                    <li key={x.transaction_id}>{x.source} → {x.target} · {inr(x.amount)} · <code>{x.transaction_id}</code></li>
                  ))}
                </ul>
                <p className="mute small">Observed time-ordered sequences, not fund attribution.</p>
              </>
            )}
          </>
        )}
      </section>
    </div>
  );
}
