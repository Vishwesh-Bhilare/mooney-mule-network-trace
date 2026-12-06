"use client";
import { useCallback, useEffect, useState } from "react";
import { useAnalysis } from "@/components/AnalysisContext";
import GraphView, { type GEdge, type GNode } from "@/components/GraphView";
import { API, api, msg, type NetworkDetail, type NetworkSummary } from "@/lib/api";
import { inr, riskColor } from "@/lib/risk";

type GraphState = { nodes: GNode[]; edges: GEdge[]; key: string };
const EMPTY: GraphState = { nodes: [], edges: [], key: "" };
const nodeOf = (id: string, risk: number, ext: boolean): GNode => ({ id, risk, ext, label: id.slice(-5), color: riskColor(risk), size: 14 + risk / 5 });
const edgeOf = (s: string, t: string, count: number, amount: number): GEdge => ({ id: `${s}>${t}`, source: s, target: t, count, amount, w: 1 + Math.min(4, count / 2) });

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

  const open = useCallback(
    async (id: string) => {
      if (!aid) return;
      setNid(id); setSel(null); setInfo(null); setCaseId(null); setBusy(true); setError(null);
      try {
        const d = await api.network(aid, id);
        setDetail(d);
        setGraph({
          key: `${aid}:${id}`,
          nodes: d.accounts.map((a) => nodeOf(a.account_id, a.risk, false)),
          edges: d.edges.map((e) => edgeOf(e.source, e.target, e.count, e.amount)),
        });
      } catch (e) {
        setError(msg(e));
      } finally {
        setBusy(false);
      }
    },
    [aid],
  );

  useEffect(() => {
    setNets([]); setNid(null); setDetail(null); setGraph(EMPTY); setSel(null); setError(null); setCaseId(null);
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
  }, [aid, open]);

  const expand = async (acct: string) => {
    if (!did) return;
    setBusy(true); setInfo(null);
    try {
      const j = await api.neighbors(did, acct, 15);
      setGraph((g) => {
        const nodes = [...g.nodes];
        const edges = [...g.edges];
        const have = new Set(nodes.map((n) => n.id));
        const eids = new Set(edges.map((e) => e.id));
        const addNode = (id: string, risk: number | null) => {
          if (!have.has(id)) { have.add(id); nodes.push(nodeOf(id, risk ?? 0, true)); }
        };
        const addEdge = (e: GEdge) => {
          if (!eids.has(e.id)) { eids.add(e.id); edges.push(e); }
        };
        j.out.forEach((x) => { addNode(x.account, x.risk); addEdge(edgeOf(acct, x.account, x.transfers, x.amount)); });
        j.in.forEach((x) => { addNode(x.account, x.risk); addEdge(edgeOf(x.account, acct, x.transfers, x.amount)); });
        return { ...g, nodes, edges };
      });
      setInfo(`Added neighbours of ${acct} (top 15 in/out by amount).`);
    } catch (e) {
      setInfo(`Neo4j: ${msg(e)} (the mirror may still be loading, or this dataset is not mirrored).`);
    } finally {
      setBusy(false);
    }
  };

  const openCase = async () => {
    if (!aid || !nid) return;
    try {
      setCaseId((await api.openCase(aid, nid)).id);
    } catch (e) {
      setError(msg(e));
    }
  };

  const card = detail?.accounts.find((a) => a.account_id === sel);
  const ext = sel ? graph.nodes.find((n) => n.id === sel && n.ext) : undefined;
  const risk = card?.risk ?? ext?.risk ?? 0;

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
        <GraphView nodes={graph.nodes} edges={graph.edges} resetKey={graph.key} selected={sel} onSelect={setSel} />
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
            <p><button className="btn" disabled={busy} onClick={() => expand(sel)}>Expand neighbours</button></p>
            {info && <p className="mute small">{info}</p>}
          </>
        )}
      </section>
    </div>
  );
}
