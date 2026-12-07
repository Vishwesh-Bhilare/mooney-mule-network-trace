"use client";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useAnalysis } from "@/components/AnalysisContext";
import GraphView, { type GEdge, type GNode } from "@/components/GraphView";
import {
  API, api, msg,
  type AccountCard, type AccountTransactions, type NetworkDetail, type NetworkSummary, type PathHit,
} from "@/lib/api";
import { fmtDay, fmtDayTime, fmtTime } from "@/lib/format";
import { HIGH, REVIEW, commColor, inr, riskColor } from "@/lib/risk";

type GraphState = { nodes: GNode[]; edges: GEdge[]; key: string };
type PathState = { from: string; to: string; hits: PathHit[] };
type View = "trail" | "map" | "graph";
const EMPTY: GraphState = { nodes: [], edges: [], key: "" };
const GRAY = "#7d8ca8";

const nodeOf = (id: string, risk: number | null, ext: boolean, comm: number | null = null): GNode => ({
  id, ext, comm, risk: risk ?? 0, label: id.slice(-5), rcolor: risk === null ? GRAY : riskColor(risk), size: 22 + (risk ?? 0) / 4,
});
const edgeOf = (s: string, t: string, count: number, amount: number, flow = false): GEdge => ({
  id: `${s}>${t}`, source: s, target: t, count, amount, w: 1 + Math.min(4, count / 2), flow,
});

const COMPONENT_META = [
  { k: "Sg" as const, name: "Network position", color: "#1d2b3a" },
  { k: "Sb" as const, name: "Unusual behaviour", color: "#155e63" },
  { k: "St" as const, name: "Fast pass-through", color: "#5b8a99" },
  { k: "Sf" as const, name: "Forwarding chain", color: "#a8c3cc" },
];

/** TAMR weight for a component — from the API (backend is the single source of truth). */
const weightOf = (card: AccountCard, k: (typeof COMPONENT_META)[number]["k"]) =>
  card.weights?.[k] ?? (card.components[k].score > 0 ? card.components[k].weighted / card.components[k].score : 0);

/** Measured pixel width of an element (0 until first layout). */
function useMeasure<T extends HTMLElement>() {
  const ref = useRef<T | null>(null);
  const [w, setW] = useState(0);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    setW(el.clientWidth);
    const ro = new ResizeObserver((es) => setW(es[0].contentRect.width));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  return [ref, w] as const;
}

function StackBreakdown({ card }: { card: AccountCard }) {
  const total = COMPONENT_META.reduce((s, m) => s + card.components[m.k].weighted, 0) || 1;
  return (
    <div>
      <div className="stackbar">
        {COMPONENT_META.map((m) => (
          <i key={m.k} style={{ width: `${(100 * card.components[m.k].weighted) / total}%`, background: m.color }} />
        ))}
      </div>
      {COMPONENT_META.map((m) => (
        <div className="compline" key={m.k}>
          <span className="sq" style={{ background: m.color }} />
          <span className="nm">{m.name}</span>
          <span className="calc">{Math.round(card.components[m.k].score)} × {weightOf(card, m.k).toFixed(2)}</span>
          <span className="wt">{Math.round(card.components[m.k].weighted)}</span>
        </div>
      ))}
    </div>
  );
}

/* ---------------- Money trail: lanes over time ---------------- */

function MoneyTrail({ detail, selected, onSelect }: {
  detail: NetworkDetail; selected: string | null; onSelect: (id: string) => void;
}) {
  const [wrapRef, wrapW] = useMeasure<HTMLDivElement>();
  const transfers = detail.transfers ?? [];
  /* Replay of observed transfers: how many leading transfers (in time order)
     are lit up. Defaults to all shown; Play restarts from the first transfer.
     This replays recorded transfers — it does not simulate or trace funds. */
  const [replayIdx, setReplayIdx] = useState(transfers.length);
  const [playing, setPlaying] = useState(false);
  const prefix = useMemo(() => {
    const out = [0];
    for (const t of transfers) out.push(out[out.length - 1] + t.amount);
    return out;
  }, [transfers]);
  useEffect(() => { setReplayIdx(transfers.length); setPlaying(false); }, [detail.network_id]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (!playing) return;
    const step = Math.max(1, Math.ceil(transfers.length / 60));
    const id = setInterval(() => {
      setReplayIdx((v) => {
        const next = Math.min(transfers.length, v + step);
        if (next >= transfers.length) setPlaying(false);
        return next;
      });
    }, 600);
    return () => clearInterval(id);
  }, [playing, transfers.length]);
  const riskOf = useMemo(() => new Map(detail.accounts.map((a) => [a.account_id, a.risk])), [detail]);
  const lanes = useMemo(() => {
    const seen: string[] = [];
    const add = (a: string) => { if (!seen.includes(a)) seen.push(a); };
    for (const t of transfers) { add(t.source); add(t.destination); }
    for (const a of [...detail.accounts].sort((x, y) => y.risk - x.risk)) add(a.account_id);
    return seen;
  }, [transfers, detail]);

  if (!transfers.length) {
    return <div className="card"><h2>Money trail</h2><p className="mute">No transfers recorded inside this network.</p></div>;
  }
  const laneIdx = new Map(lanes.map((a, i) => [a, i]));
  const TOP = 36, LEFT = 150;
  // Lane height follows the lane count; column width fills the measured
  // container (min 46px, then the card scrolls instead of shrinking text).
  const LANE_H = lanes.length <= 6 ? 104 : lanes.length <= 10 ? 84 : lanes.length <= 14 ? 68 : 56;
  const containerW = wrapW || 900;
  const COL_W = Math.max(46, Math.min(92, (containerW - LEFT - 16) / Math.max(1, transfers.length)));
  const W = Math.ceil(LEFT + transfers.length * COL_W + 16);
  const H = TOP + lanes.length * LANE_H + 34;
  const cy = (a: string) => TOP + (laneIdx.get(a) ?? 0) * LANE_H + LANE_H / 2;
  let prevDay = "";

  const movedSoFar = prefix[Math.min(replayIdx, prefix.length - 1)] ?? 0;
  const play = () => { if (replayIdx >= transfers.length) setReplayIdx(0); setPlaying(true); };
  return (
    <div className="card" style={{ overflow: "auto" }} ref={wrapRef}>
      <h2>Money trail replay</h2>
      <p className="mute small" style={{ marginTop: 0 }}>
        Each line is an account. Each arrow is one transfer, in time order from left to right. Spacing is not to scale.
        This is a <b>replay of observed transfers</b> — it does not simulate anything or trace specific funds (money is fungible).
      </p>
      <div className="row" style={{ marginBottom: 8 }}>
        {playing
          ? <button className="btn-primary" onClick={() => setPlaying(false)}>⏸ Pause replay</button>
          : <button className="btn-primary" onClick={play}>▶ {replayIdx >= transfers.length || replayIdx === 0 ? "Play replay" : "Resume replay"}</button>}
        <input type="range" min={0} max={transfers.length} value={replayIdx} aria-label="Replay position"
          style={{ flex: 1, minWidth: 140 }}
          onChange={(e) => { setPlaying(false); setReplayIdx(Number(e.target.value)); }} />
        <span className="mute small">
          <b style={{ color: "#22303e" }}>{inr(movedSoFar)}</b> moved · {replayIdx}/{transfers.length} transfers
          {replayIdx > 0 ? ` · up to ${fmtDayTime(transfers[replayIdx - 1].timestamp)}` : ""}
        </span>
      </div>
      <svg viewBox={`0 0 ${W} ${H}`} width={W} height={H} style={{ display: "block" }} role="img" aria-label="Transfers between accounts over time">
        <defs>
          <marker id="arrT" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="5" markerHeight="5" orient="auto-start-reverse">
            <path d="M0 0L10 5L0 10z" fill="#1d5c66" />
          </marker>
          <marker id="arrR" viewBox="0 0 10 10" refX="8" refY="5" markerWidth="5" markerHeight="5" orient="auto-start-reverse">
            <path d="M0 0L10 5L0 10z" fill="#b0262c" />
          </marker>
        </defs>
        {lanes.map((a) => (
          <g key={a} onClick={() => onSelect(a)} style={{ cursor: "pointer" }}>
            {a === selected && <rect x={0} y={TOP + laneIdx.get(a)! * LANE_H} width={W} height={LANE_H} fill="#e7efec" />}
            <line x1={LEFT} y1={cy(a)} x2={W - 10} y2={cy(a)} stroke="#c9d4d0" strokeWidth="1" />
            <text x={12} y={cy(a) - 3} fontSize="13" fontWeight="700" fill="#22303e">{a}</text>
            <text x={12} y={cy(a) + 14} fontSize="11" fill={riskColor(riskOf.get(a) ?? 0)}>risk {Math.round(riskOf.get(a) ?? 0)}</text>
          </g>
        ))}
        {transfers.map((t, i) => {
          const day = fmtDay(t.timestamp);
          const dayLabel = day !== prevDay ? day : null;
          prevDay = day;
          const x = LEFT + i * COL_W + COL_W / 2;
          const y1 = cy(t.source), y2 = cy(t.destination);
          const hot = selected !== null && (t.source === selected || t.destination === selected);
          const color = hot ? "#b0262c" : "#1d5c66";
          const labelDy = y2 > y1 ? -8 : 17;
          const amt = t.amount >= 1000 ? `${(t.amount / 1000).toFixed(1)}k` : `₹${Math.round(t.amount)}`;
          const ahead = i >= replayIdx; // not yet reached in the replay: ghosted
          return (
            <g key={t.transaction_id} onClick={() => onSelect(t.source)} style={{ cursor: "pointer", opacity: ahead ? 0.13 : 1 }}>
              <title>{`${t.transaction_id} · ${t.source} → ${t.destination} · ${inr(t.amount)} · ${fmtDayTime(t.timestamp)}`}</title>
              {dayLabel && <text x={x} y={18} textAnchor="middle" fontSize="12" fontWeight="700" fill="#475569">{dayLabel}</text>}
              <line x1={x} y1={y1} x2={x} y2={y2 + (y2 > y1 ? -7 : 7)} stroke={color} strokeWidth="1.7" markerEnd={`url(#${hot ? "arrR" : "arrT"})`} />
              <circle cx={x} cy={y1} r="3.6" fill={color} />
              <text x={x} y={y1 + labelDy} textAnchor="middle" fontSize="11" fill="#334155" pointerEvents="none">{amt}</text>
              <text x={x} y={H - 6} textAnchor="middle" fontSize="10.5" fill="#64748b" pointerEvents="none">{fmtTime(t.timestamp)}</text>
            </g>
          );
        })}
      </svg>
      <p className="small" style={{ marginBottom: 0 }}>
        <span className="red">Red arrows</span> <span className="mute">touch the selected account. Faded arrows happen later in the replay. Amounts in thousands of rupees where shown as “k”.</span>
      </p>
    </div>
  );
}

/* ---------------- Layered network map ---------------- */

function LayeredMap({ detail, selected, onSelect }: {
  detail: NetworkDetail; selected: string | null; onSelect: (id: string) => void;
}) {
  const [wrapRef, wrapW] = useMeasure<HTMLDivElement>();
  const { pos, W, H, maxCol, NW, NH } = useMemo(() => {
    // Layer by longest path in the SCC-condensed DAG: strongly connected
    // accounts (cycles) share one layer instead of inflating columns
    // around the loop (the old relaxation produced up to 56 phantom layers).
    const ids = detail.accounts.map((a) => a.account_id);
    const out = new Map<string, string[]>(ids.map((id) => [id, []]));
    const radj = new Map<string, string[]>(ids.map((id) => [id, []]));
    for (const e of detail.edges) { out.get(e.source)?.push(e.target); radj.get(e.target)?.push(e.source); }
    const seen = new Set<string>();
    const order: string[] = [];
    for (const s of ids) {
      if (seen.has(s)) continue;
      seen.add(s);
      const stack: [string, number][] = [[s, 0]];
      while (stack.length) {
        const top = stack[stack.length - 1];
        const nbrs = out.get(top[0]) ?? [];
        if (top[1] < nbrs.length) {
          const w = nbrs[top[1]];
          top[1] += 1;
          if (!seen.has(w)) { seen.add(w); stack.push([w, 0]); }
        } else { order.push(top[0]); stack.pop(); }
      }
    }
    const comp = new Map<string, number>();
    let nc = 0;
    for (let i = order.length - 1; i >= 0; i--) {
      const s = order[i];
      if (comp.has(s)) continue;
      const cid = nc++;
      comp.set(s, cid);
      const st = [s];
      while (st.length) {
        const v = st.pop()!;
        for (const w of radj.get(v) ?? []) if (!comp.has(w)) { comp.set(w, cid); st.push(w); }
      }
    }
    const cadj = new Map<number, Set<number>>();
    const indeg = new Array<number>(nc).fill(0);
    for (const e of detail.edges) {
      const cs = comp.get(e.source)!, ct = comp.get(e.target)!;
      if (cs === ct) continue;
      const set = cadj.get(cs) ?? new Set<number>();
      if (!set.has(ct)) { set.add(ct); cadj.set(cs, set); indeg[ct] += 1; }
    }
    const clayer = new Array<number>(nc).fill(0);
    const queue: number[] = [];
    for (let c = 0; c < nc; c++) if (indeg[c] === 0) queue.push(c);
    while (queue.length) {
      const c = queue.shift()!;
      for (const nb of cadj.get(c) ?? []) {
        clayer[nb] = Math.max(clayer[nb], clayer[c] + 1);
        indeg[nb] -= 1;
        if (indeg[nb] === 0) queue.push(nb);
      }
    }
    const cols = new Map<number, string[]>();
    for (const a of detail.accounts) {
      const c = clayer[comp.get(a.account_id)!] ?? 0;
      cols.set(c, [...(cols.get(c) ?? []), a.account_id]);
    }
    const maxCol = Math.max(0, ...cols.keys());
    const maxRows = Math.max(1, ...[...cols.values()].map((v) => v.length));
    // Natural pixel size from the measured container: columns stretch to
    // fill it, and the card scrolls instead of shrinking the diagram.
    const CW = wrapW || 900;
    const colW = Math.max(168, CW / (maxCol + 1));
    const NWd = Math.max(92, Math.min(150, colW - 26));
    const NHd = 42;
    const slotH = maxRows <= 4 ? 104 : maxRows <= 6 ? 90 : maxRows <= 8 ? 78 : 66;
    const H = Math.max(430, maxRows * slotH + 50);
    const W = Math.ceil((maxCol + 1) * colW + 36);
    const riskOf = new Map(detail.accounts.map((a) => [a.account_id, a.risk]));
    const pos = new Map<string, { x: number; y: number; col: number }>();
    for (const [c, colIds] of cols) {
      const sorted = [...colIds].sort((x, y) => (riskOf.get(y) ?? 0) - (riskOf.get(x) ?? 0));
      const startY = (H - sorted.length * slotH) / 2;
      sorted.forEach((id, i) => pos.set(id, {
        x: 18 + c * colW + (colW - NWd) / 2,
        y: startY + i * slotH + (slotH - NHd) / 2,
        col: c,
      }));
    }
    return { pos, W, H, maxCol, NW: NWd, NH: NHd };
  }, [detail, wrapW]);

  const maxAmt = Math.max(1, ...detail.edges.map((e) => e.amount));

  return (
    <div className="card" style={{ overflow: "auto" }} ref={wrapRef}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "baseline", gap: 12 }}>
        <b>Upstream</b>
        <span className="mute small">Left to right follows the direction of transfers. Line width shows total amount. Dashed red lines send money back.</span>
        <b>Downstream</b>
      </div>
      <svg viewBox={`0 0 ${W} ${H}`} width={W} height={H} style={{ display: "block" }} role="img" aria-label="Accounts layered by transfer direction">
        {detail.edges.map((e) => {
          const s = pos.get(e.source), d = pos.get(e.target);
          if (!s || !d) return null;
          const back = d.col <= s.col;
          const x1 = s.x + NW, y1 = s.y + NH / 2, x2 = d.x, y2 = d.y + NH / 2;
          // Intra-column (cycle) edges loop out to the right of the cards
          // instead of crossing neighbouring columns.
          const path = d.col === s.col
            ? `M${x1} ${y1} C${x1 + 44} ${y1}, ${x2 + NW + 44} ${y2}, ${x2 + NW} ${y2}`
            : `M${x1} ${y1} C${x1 + 56} ${y1}, ${x2 - 56} ${y2}, ${x2} ${y2}`;
          return (
            <path key={`${e.source}>${e.target}`} d={path}
              fill="none" stroke={back ? "#c0454f" : "#9db8bc"} strokeWidth={1 + 6 * Math.sqrt(e.amount / maxAmt)}
              strokeDasharray={back ? "5 4" : undefined} opacity={back ? 0.85 : 0.55} />
          );
        })}
        {detail.accounts.map((a) => {
          const p = pos.get(a.account_id);
          if (!p) return null;
          return (
            <g key={a.account_id} onClick={() => onSelect(a.account_id)} style={{ cursor: "pointer" }}>
              <title>{a.account_id}</title>
              <rect x={p.x} y={p.y} width={NW} height={NH} rx="7" fill="#ffffff"
                stroke={a.account_id === selected ? "#14565e" : "#d5dde2"} strokeWidth={a.account_id === selected ? 2 : 1} />
              <rect x={p.x} y={p.y + 3} width="5" height={NH - 6} rx="2" fill={riskColor(a.risk)} />
              <text x={p.x + 14} y={p.y + 19} fontSize="14" fontWeight="700" fill="#22303e">{a.account_id.slice(-5)}</text>
              <text x={p.x + 14} y={p.y + 35} fontSize="11" fill={riskColor(a.risk)}>risk {Math.round(a.risk)}</text>
            </g>
          );
        })}
      </svg>
      {maxCol === 0 && <p className="mute small">All accounts sit in one layer — transfers here mostly cycle back.</p>}
    </div>
  );
}

/* ---------------- Explorer page ---------------- */

export default function Explorer() {
  const { current } = useAnalysis();
  const aid = current?.analysis_id ?? null;
  const did = current?.dataset_id ?? null;
  const router = useRouter();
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
  const [view, setView] = useState<View>("trail");
  const [acctHist, setAcctHist] = useState<AccountTransactions | null>(null);
  const [tab, setTab] = useState<"tx" | "conn">("tx");
  const [showLegend, setShowLegend] = useState(false);

  const clearPath = useCallback(() => { setPathFrom(null); setPathRes(null); setHl([]); }, []);

  const open = useCallback(async (id: string) => {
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
      setSel(d.accounts[0]?.account_id ?? null);
      // Default view by lane readability: few accounts -> Money trail (it
      // scrolls horizontally at natural size); many accounts -> layered map.
      setView(d.accounts.length <= 10 ? "trail" : "map");
    } catch (e) {
      setError(msg(e));
    } finally {
      setBusy(false);
    }
  }, [aid, clearPath]);

  useEffect(() => {
    setNets([]); setNid(null); setDetail(null); setGraph(EMPTY); setSel(null); setError(null); setCaseId(null); clearPath();
    if (!aid) return;
    let alive = true;
    api.networks(aid)
      .then((list) => {
        if (!alive) return;
        setNets(list);
        const want = window.location.hash.slice(1);
        const target = want && list.some((n) => n.network_id === want) ? want : list[0]?.network_id;
        if (target) open(target);
      })
      .catch((e) => alive && setError(msg(e)));
    return () => { alive = false; };
  }, [aid, open, clearPath]);

  useEffect(() => {
    setTab("tx"); setAcctHist(null);
    if (!aid || !sel) return;
    let alive = true;
    api.accountTransactions(aid, sel, 5)
      .then((h) => alive && setAcctHist(h))
      .catch(() => alive && setAcctHist(null));
    return () => { alive = false; };
  }, [aid, sel]);

  const expand = async (acct: string) => {
    if (!did) return;
    setBusy(true); setInfo(null);
    try {
      const j = await api.neighbors(did, acct, 15);
      setGraph((g) => {
        const have = new Set(g.nodes.map((n) => n.id));
        const eids = new Set(g.edges.map((e) => e.id));
        const addN = [...j.out, ...j.in].map((x) => nodeOf(x.account, x.risk, true)).filter((n) => !have.has(n.id));
        const addE = [
          ...j.out.map((x) => edgeOf(acct, x.account, x.transfers, x.amount)),
          ...j.in.map((x) => edgeOf(x.account, acct, x.transfers, x.amount)),
        ].filter((e) => !eids.has(e.id));
        return { ...g, nodes: [...g.nodes, ...addN], edges: [...g.edges, ...addE] };
      });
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
      if (!best) { setHl([]); return; }
      setGraph((g) => {
        const have = new Set(g.nodes.map((n) => n.id));
        const eids = new Set(g.edges.map((e) => e.id));
        const addN = best.transfers.flatMap((x) => [nodeOf(x.source, null, true), nodeOf(x.target, null, true)]).filter((n) => !have.has(n.id));
        const addE = best.transfers.map((x) => edgeOf(x.source, x.target, 1, x.amount)).filter((e) => !eids.has(e.id));
        return { ...g, nodes: [...g.nodes, ...addN], edges: [...g.edges, ...addE] };
      });
      setHl(best.transfers.map((x) => `${x.source}>${x.target}`));
    } catch (e) {
      setPathRes(null);
      setInfo(`Neo4j: ${msg(e)}`);
    } finally {
      setBusy(false);
    }
  };

  const onSelect = (id: string | null) => {
    if (!id) { setPathFrom(null); setSel(null); return; }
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
    if (caseId) { router.push(`/investigations/${caseId}`); return; }
    try {
      const id = (await api.openCase(aid, nid)).id;
      setCaseId(id);
      router.push(`/investigations/${id}`);
    } catch (e) {
      setError(msg(e));
    }
  };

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
    return [...m.values()].sort((a, b) => b.amount - a.amount).map((c) => ({ ...c, dir: [...c.dirs].join(" ") }));
  }, [graph, sel]);

  const card = detail?.accounts.find((a) => a.account_id === sel);
  const ext = sel ? graph.nodes.find((n) => n.id === sel && n.ext) : undefined;
  const risk = card?.risk ?? ext?.risk ?? 0;
  const best = pathRes?.hits[0];

  const txCount = detail?.transfers?.length ?? detail?.edges.reduce((s, e) => s + e.count, 0) ?? 0;
  const firstTx = detail?.transfers?.[0]?.timestamp ?? null;
  const lastTx = detail?.transfers?.[detail.transfers.length - 1]?.timestamp ?? null;
  const heading = !detail ? "Networks" : view === "trail"
    ? `${detail.network_id}: money moving between ${detail.size} accounts`
    : view === "map" ? `${detail.network_id}: how the money is layered` : `${detail.network_id}: network graph`;
  const subline = !detail ? "Choose a network to review its transfers. Scores rank accounts for review; they do not show wrongdoing."
    : view === "trail" ? `${txCount} transfers, ${inr(detail.internal_volume)}, ${fmtDay(firstTx)} to ${fmtDay(lastTx)}. ${Math.round(detail.coordination)}% of what these accounts send stays inside the group.`
    : view === "map" ? `${detail.size} accounts, ${txCount} transfers, ${inr(detail.internal_volume)}. Network risk ${Math.round(detail.risk)}.`
    : detail.caveat;

  return (
    <div className="expage">
      <div className="extop">
        <div>
          <h1>{heading}</h1>
          <p className="mute" style={{ margin: "2px 0 0" }}>{busy ? "Loading…" : subline}</p>
          {error && <p className="err">{error}</p>}
        </div>
        <div className="row">
          <select value={nid ?? ""} onChange={(e) => e.target.value && open(e.target.value)} disabled={!nets.length} title="Detected network">
            {!nets.length && <option value="">no networks</option>}
            {nets.map((n) => <option key={n.network_id} value={n.network_id}>{n.network_id} · risk {Math.round(n.risk)}</option>)}
          </select>
          <div className="seg">
            <button className={view === "trail" ? "on" : ""} disabled={!detail} onClick={() => setView("trail")}>Money trail</button>
            <button className={view === "map" ? "on" : ""} disabled={!detail} onClick={() => setView("map")}>Network map</button>
            <button className={view === "graph" ? "on" : ""} disabled={!detail} onClick={() => setView("graph")}>Graph</button>
          </div>
          <button className="btn-primary" disabled={!detail || busy} onClick={openCase}>Open case</button>
        </div>
      </div>

      {!current && <p className="mute">No analysis selected.</p>}
      {!detail && current && (
        <div className="card">
          <p className="mute" style={{ margin: 0 }}>
            {busy || nets.length === 0 ? "Loading networks…" : "Select a network above to review its transfers."}
          </p>
        </div>
      )}
      {detail && view === "trail" && (
        <div className="netsplit">
          <MoneyTrail detail={detail} selected={sel} onSelect={(id) => setSel(id)} />
          <section className="card" style={{ overflow: "auto" }}>
            <p className="lbl" style={{ marginBottom: 2 }}>Selected account</p>
            {card ? (
              <>
                <h2 style={{ fontSize: 20, margin: "2px 0 8px" }}>{card.account_id}</h2>
                <div><span className="bignum" style={{ color: riskColor(card.risk) }}>{Math.round(card.risk)}</span>{" "}
                  <span className="mute">of 100, {card.risk >= HIGH ? "high priority" : card.risk >= REVIEW ? "needs review" : "watch"}</span></div>
                <StackBreakdown card={card} />
                <h2 style={{ marginTop: 16 }}>Why it was flagged</h2>
                {card.factors.length ? card.factors.map((f) => <div className="factorrow" key={f}>{f}</div>) : <p className="mute">No single dominant factor</p>}
                <div className="row" style={{ marginTop: 14 }}>
                  <Link className="btn btn-primary" href={`/accounts/${encodeURIComponent(card.account_id)}`} style={{ padding: "7px 13px", borderRadius: 6 }}>View account</Link>
                  <button onClick={() => { setView("graph"); setPathFrom(card.account_id); setInfo(null); }}>Trace from here</button>
                </div>
              </>
            ) : <p className="mute">Select an account in the trail.</p>}
          </section>
        </div>
      )}

      {detail && view === "map" && (
        <div className="netscroll">
          <LayeredMap detail={detail} selected={sel} onSelect={(id) => setSel(id)} />
          {sel && (
            <p className="mute small" style={{ marginTop: 8 }}>
              Selected <b>{sel}</b> — switch to <button className="lnk" style={{ border: 0, background: "none", padding: 0, color: "#14565e", fontWeight: 600 }} onClick={() => setView("trail")}>Money trail</button> to see its transfers, or{" "}
              <Link className="lnk" href={`/accounts/${encodeURIComponent(sel)}`}>open the account</Link>.
            </p>
          )}
        </div>
      )}

      {detail && view === "graph" && (
        <div className="graphview">
          <section className="graph">
            <div className="toolbar">
              <button onClick={() => setMode((m) => (m === "risk" ? "community" : "risk"))}>Colour by: {mode}</button>
              <button onClick={() => setShowLegend((v) => !v)}>Legend</button>
              {(hl.length > 0 || pathFrom) && <button onClick={clearPath}>Clear path</button>}
              {pathFrom && <span className="legend">Click the target account for the path from {pathFrom}</span>}
            </div>
            {showLegend && (
              <div className="legendbox">
                <div className="lbl" style={{ marginTop: 0 }}>Legend</div>
                <div><span className="sw" style={{ background: riskColor(80) }} />High risk (≥{HIGH})</div>
                <div><span className="sw" style={{ background: riskColor(60) }} />Needs review (≥{REVIEW})</div>
                <div><span className="sw" style={{ background: riskColor(10) }} />Watch (&lt;{REVIEW})</div>
                <div><span className="sw" style={{ background: GRAY }} />Outside the network</div>
                <p className="mute small">Hexagons are accounts; red edges are transfers inside the detected network. Observed patterns only — not proof of wrongdoing.</p>
              </div>
            )}
            <GraphView nodes={graph.nodes} edges={graph.edges} resetKey={graph.key} selected={sel} onSelect={onSelect} mode={mode} highlight={hl} />
          </section>

          <section className="gside">
            <h2 className="lbl">Details</h2>
            {!sel && <p className="mute">Select an account in the graph.</p>}
            {sel && (
              <>
                <div className="sumhead"><b>Account Summary</b></div>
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
                    <ul>{card.factors.length ? card.factors.map((f) => <li key={f}>{f}</li>) : <li className="mute">No single dominant factor</li>}</ul>
                    <h2 className="lbl">Score components</h2>
                    {(["Sg", "Sb", "St", "Sf"] as const).map((k) => (
                      <div className="comprow" key={k}>
                        <span className="k">{k}</span>
                        <span className="bar"><i style={{ width: `${Math.min(100, card.components[k].score)}%`, background: riskColor(card.components[k].score) }} /></span>
                        <span className="v">{card.components[k].score.toFixed(1)} <span className="mute">(+{card.components[k].weighted.toFixed(1)})</span></span>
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
                <p style={{ marginTop: 12 }}>
                  <button className="btn" disabled={busy} onClick={() => expand(sel)}>Expand neighbours</button>{" "}
                  <button disabled={busy} onClick={() => { setPathFrom(sel); setInfo(null); }}>Trace path from here</button>{" "}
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
      )}
    </div>
  );
}
