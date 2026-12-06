"use client";
import { useCallback, useEffect, useMemo, useState } from "react";
import { useAnalysis } from "@/components/AnalysisContext";
import GraphView, { type GEdge, type GNode } from "@/components/GraphView";
import { API, api, msg, type NetworkDetail, type NetworkSummary, type PathHit } from "@/lib/api";
import { commColor, inr, riskColor } from "@/lib/risk";

type GraphState = { nodes: GNode[]; edges: GEdge[]; key: string };
type PathState = { from: string; to: string; hits: PathHit[] };
const EMPTY: GraphState = { nodes: [], edges: [], key: "" };
const GRAY = "#7d8ca8";

const nodeOf = (id: string, risk: number | null, ext: boolean, comm: number | null = null): GNode => ({
  id, ext, comm, risk: risk ?? 0, label: id.slice(-5), rcolor: risk === null ? GRAY : riskColor(risk), size: 14 + (risk ?? 0) / 5,
});
const edgeOf = (s: string, t: string, count: number, amount: number): GEdge => ({
  id: `${s}>${t}`, source: s, target: t, count, amount, w: 1 + Math.min(4, count / 2),
});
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
          edges: d.edges.map((e) => edgeOf(e.source, e.target, e.count, e.amount)),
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
      <aside>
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
            <button onClick={() => setMode((m) => (m === "risk" ? "community" : "risk"))}>Colour by: {mode}</button>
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
        <GraphView nodes={graph.nodes} edges={graph.edges} resetKey={graph.key} selected={sel} onSelect={onSelect} mode={mode} highlight={hl} />
      </section>

      <section className="side">
        <h2 className="lbl">Details</h2>
        {!detail && <p className="mute">Select a network, then an account.</p>}
        {detail && !sel && (
          <>
            <b>{detail.network_id}</b>
            <div className="mute">{detail.size} accounts · internal volume {inr(detail.internal_volume)}</div>
            <p>{detail.caveat}</p>
            <button className="btn" onClick={openCase}>Open case + report</button>
            {caseId && (
              <p className="mute small">
                Case <code>{caseId.slice(0, 8)}</code> opened ·{" "}
                <a className="lnk" href={`${API}/api/cases/${caseId}/report?format=md`} target="_blank" rel="noreferrer">report</a>
              </p>
            )}
          </>
        )}
        {sel && (
          <>
            <b>{sel}</b> <span className="badge" style={{ color: riskColor(risk) }}>risk {risk.toFixed(1)}</span>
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
            <p>
              <button className="btn" disabled={busy} onClick={() => expand(sel)}>Expand neighbours</button>{" "}
              <button className="btn" disabled={busy} onClick={() => { setPathFrom(sel); setInfo(null); }}>Trace path from here</button>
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
