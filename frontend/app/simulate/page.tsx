"use client";
import { useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { simApi, msg, type SimMode, type SimResult } from "@/lib/api";
import { fmtTime, inrShort } from "@/lib/format";
import { HIGH, REVIEW, inr, riskColor } from "@/lib/risk";

type ModeMeta = { id: SimMode; label: string; blurb: string };
const FALLBACK_MODES: ModeMeta[] = [
  { id: "direct", label: "Direct transfer", blurb: "Origin sends the full amount straight to the destination. No path, no intermediary." },
  { id: "layered", label: "Layered via intermediaries", blurb: "Funds pass through different bank accounts one after another, then reach the destination." },
  { id: "fan_in", label: "Gather into one account", blurb: "Funds in different accounts are brought together into a single collector, which forwards them on." },
  { id: "scatter_gather", label: "Split & recombine", blurb: "The amount is split across several accounts first, then recombined at the destination." },
  { id: "tree", label: "Branching tree", blurb: "No straight line: funds branch out like a tree, spreading through many intermediaries, then recombining at the destination." },
];
const COMP_LABEL: Record<string, string> = {
  chain: "Layered through intermediaries",
  passthrough: "Quickly passed on",
  dwell: "Very little time held",
  structure: "Many accounts involved",
  symmetry: "Passes on almost everything",
  amount: "Large amount",
};
/* Outcome only — no workings shown to customers. */
const signalWord = (s: number) => (s >= 70 ? "Strong signal" : s >= 50 ? "Moderate signal" : s >= 25 ? "Some signal" : "No signal");

/* log-scale sliders so ₹1,000 … ₹50,00,000 and 15min … 48h are both reachable */
const AMIN = 1_000, AMAX = 5_000_000;
const aToS = (v: number) => Math.round(100 * (Math.log(v) - Math.log(AMIN)) / (Math.log(AMAX) - Math.log(AMIN)));
const sToA = (p: number) => Math.round(Math.exp(Math.log(AMIN) + (p / 100) * (Math.log(AMAX) - Math.log(AMIN))) / 100) * 100;
const DMIN = 0.25, DMAX = 48;
const dToS = (v: number) => Math.round(100 * (Math.log(v) - Math.log(DMIN)) / (Math.log(DMAX) - Math.log(DMIN)));
const sToD = (p: number) => Math.max(DMIN, Math.round(Math.exp(Math.log(DMIN) + (p / 100) * (Math.log(DMAX) - Math.log(DMIN))) * 4) / 4);
const fmtDelay = (h: number) => (h < 1 ? `${Math.round(h * 60)} min` : `${Number(h.toFixed(2))}h`);

/* Layout by flow columns (origin → … → destination), so chains, fans and
   branching trees all draw correctly — height grows with the widest level. */
function layout(res: SimResult): { pos: Record<string, { x: number; y: number }>; height: number; maxRows: number } {
  const pos: Record<string, { x: number; y: number }> = {};
  if (res.accounts.length && res.accounts.every((a) => a.col !== undefined)) {
    const byCol = new Map<number, typeof res.accounts>();
    res.accounts.forEach((a) => { const g = byCol.get(a.col!) ?? []; g.push(a); byCol.set(a.col!, g); });
    const cols = [...byCol.keys()].sort((x, y) => x - y);
    const maxRows = Math.max(...[...byCol.values()].map((g) => g.length));
    const height = Math.max(420, maxRows * 118);
    cols.forEach((c, ci) => {
      const g = byCol.get(c)!.slice().sort((a, b) => (a.row ?? 0) - (b.row ?? 0));
      const x = cols.length === 1 ? 500 : 100 + ci * (800 / (cols.length - 1));
      g.forEach((a, i) => {
        pos[a.id] = { x, y: g.length === 1 ? height / 2 : 72 + i * ((height - 144) / (g.length - 1)) };
      });
    });
    return { pos, height, maxRows };
  }
  res.accounts.forEach((a, i) => {
    pos[a.id] = { x: res.accounts.length === 1 ? 500 : 90 + i * (820 / (res.accounts.length - 1)), y: 210 };
  });
  return { pos, height: 420, maxRows: 1 };
}

export default function SimulatePage() {
  const [modes, setModes] = useState<ModeMeta[]>(FALLBACK_MODES);
  const [mode, setMode] = useState<SimMode>("layered");
  const [amount, setAmount] = useState(250_000);
  const [intermediaries, setIntermediaries] = useState(3);
  const [sourceCount, setSourceCount] = useState(4);
  const [splitCount, setSplitCount] = useState(4);
  const [retention, setRetention] = useState(2);
  const [delay, setDelay] = useState(1);
  const [repeats, setRepeats] = useState(1);
  const [treeDepth, setTreeDepth] = useState(2);

  const [res, setRes] = useState<SimResult | null>(null);
  const [compare, setCompare] = useState<{ mode: SimMode; label: string; score: number; band: string }[]>([]);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [active, setActive] = useState(-1);
  const [playing, setPlaying] = useState(false);
  const fetchSeq = useRef(0);

  const [modesFromApi, setModesFromApi] = useState(false);
  useEffect(() => {
    simApi.modes().then((r) => {
      setModes(r.modes); setModesFromApi(true);
      // If a running backend is older than this frontend, fall back to a mode it supports.
      setMode((prev) => (r.modes.some((m) => m.id === prev) ? prev : (r.modes[0]?.id ?? prev)));
    }).catch(() => {});
  }, []);

  const params = useMemo(() => ({
    mode, total_amount: amount, intermediaries, source_count: sourceCount,
    split_count: splitCount, retention_pct: retention, delay_hours: delay, repeats, tree_depth: treeDepth,
  }), [mode, amount, intermediaries, sourceCount, splitCount, retention, delay, repeats, treeDepth]);

  useEffect(() => {
    const seq = ++fetchSeq.current;
    setBusy(true);
    const t = setTimeout(() => {
      const base = { total_amount: amount, retention_pct: retention, delay_hours: delay };
      const perMode = (m: SimMode) => simApi.simulate({
        ...base, mode: m, repeats: 1, intermediaries, source_count: sourceCount,
        split_count: m === "tree" ? Math.min(3, splitCount) : splitCount, tree_depth: treeDepth,
      });
      // Main simulation first; the comparison paths are best-effort extras —
      // one failing (e.g. an older backend without tree mode) must never
      // strand the page on "Waiting…" with no result and no error.
      (async () => {
        try {
          const main = await simApi.simulate(params);
          if (seq !== fetchSeq.current) return;
          setRes(main); setErr(null); setActive(-1); setPlaying(false);
        } catch (e) {
          if (seq === fetchSeq.current) setErr(msg(e));
          return;
        }
        const settled = await Promise.allSettled(
          (["direct", "layered", "fan_in", "scatter_gather", "tree"] as SimMode[]).map(perMode));
        if (seq !== fetchSeq.current) return;
        const rows = settled
          .filter((s): s is PromiseFulfilledResult<SimResult> => s.status === "fulfilled")
          .map((s) => s.value)
          .map((r) => ({ mode: r.params.mode, label: r.mode_label, score: r.prediction.score, band: r.prediction.band }));
        rows.sort((a, b) => a.score - b.score);
        setCompare(rows);
      })().finally(() => { if (seq === fetchSeq.current) setBusy(false); });
    }, 350);
    return () => clearTimeout(t);
  }, [params, amount, retention, delay, intermediaries, sourceCount, splitCount, treeDepth]);

  const nTx = res?.transactions.length ?? 0;
  useEffect(() => {
    if (!playing) return;
    const t = setInterval(() => {
      setActive((a) => {
        if (a + 1 >= nTx) { setPlaying(false); return a; }
        return a + 1;
      });
    }, 1150);
    return () => clearInterval(t);
  }, [playing, nTx]);

  const balances = useMemo(() => {
    const b = new Map<string, number>();
    if (!res) return b;
    res.accounts.forEach((a) => b.set(a.id, a.initial_balance));
    for (let i = 0; i <= active && i < nTx; i++) {
      const tx = res.transactions[i];
      b.set(tx.source, (b.get(tx.source) ?? 0) - tx.amount);
      b.set(tx.destination, (b.get(tx.destination) ?? 0) + tx.amount);
    }
    return b;
  }, [res, active, nTx]);

  const { pos, height: svgH, maxRows } = res ? layout(res) : { pos: {}, height: 420, maxRows: 1 };
  const nodeR = maxRows > 6 ? 32 : 42;
  const activeTx = res && active >= 0 ? res.transactions[active] : null;
  const meta = modes.find((m) => m.id === mode) ?? FALLBACK_MODES[2];
  const pred = res?.prediction;
  const bandCls = pred && pred.score >= HIGH ? "high" : pred && pred.score >= REVIEW ? "review" : "watch";

  const applyPreset = (p: Partial<typeof params> & { mode: SimMode }) => {
    setMode(p.mode);
    if (p.total_amount) setAmount(p.total_amount);
    if (p.intermediaries) setIntermediaries(p.intermediaries);
    if (p.source_count) setSourceCount(p.source_count);
    if (p.split_count) setSplitCount(p.split_count);
    if (p.retention_pct !== undefined) setRetention(p.retention_pct);
    if (p.delay_hours) setDelay(p.delay_hours);
    if (p.repeats) setRepeats(p.repeats);
    if (p.tree_depth) setTreeDepth(p.tree_depth);
  };

  const countSlider = mode === "layered"
    ? { label: "Intermediary accounts in the chain", value: intermediaries, set: setIntermediaries, min: 1, max: 5 }
    : mode === "fan_in"
      ? { label: "Source accounts gathered together", value: sourceCount, set: setSourceCount, min: 2, max: 6 }
      : mode === "scatter_gather"
        ? { label: "Accounts the amount is split across", value: splitCount, set: setSplitCount, min: 2, max: 6 }
        : mode === "tree"
          ? { label: "Each account branches to", value: Math.min(3, splitCount), set: setSplitCount, min: 2, max: 3 }
          : null;

  return (
    <main className="page">
      <h1>Fund-flow simulator</h1>
      <p className="mute" style={{ marginTop: 2, maxWidth: 760 }}>
        Move <b>X rupees</b> from an origin account to a destination — directly, through other bank
        accounts, gathered together, split and recombined, or branching out like a tree — and see how TRACE assesses the route.
        Slower hops or smaller splits make the movement harder to spot.
      </p>

      <div className="row" style={{ margin: "10px 0 4px" }}>
        <button className="btn" onClick={() => applyPreset({ mode: "direct", total_amount: 250000, delay_hours: 1, repeats: 1 })}>Ordinary transfer</button>
        <button className="btn" onClick={() => applyPreset({ mode: "layered", total_amount: 250000, intermediaries: 3, delay_hours: 1, retention_pct: 2, repeats: 1 })}>Layered via 3 accounts</button>
        <button className="btn" onClick={() => applyPreset({ mode: "fan_in", total_amount: 250000, source_count: 4, delay_hours: 1, retention_pct: 2, repeats: 1 })}>Gather from 4 accounts</button>
        <button className="btn" onClick={() => applyPreset({ mode: "scatter_gather", total_amount: 250000, split_count: 4, delay_hours: 1, retention_pct: 2, repeats: 1 })}>Split &amp; recombine</button>
        {(!modesFromApi || modes.some((m) => m.id === "tree")) && (
          <button className="btn" onClick={() => applyPreset({ mode: "tree", total_amount: 250000, split_count: 2, tree_depth: 2, delay_hours: 1, retention_pct: 2, repeats: 1 })}>Branching tree</button>
        )}
        <button className="btn" onClick={() => applyPreset({ mode: "layered", total_amount: 250000, intermediaries: 3, delay_hours: 24, retention_pct: 2, repeats: 1 })}>Same layering, but slow (24h hops)</button>
        <Link className="btn" href="/tracker" style={{ padding: "7px 13px", borderRadius: 6, textDecoration: "none" }}>Track a real route on the graph →</Link>
      </div>

      <div className="sim-layout">
        {/* ---------- controls ---------- */}
        <section className="card" style={{ padding: 18 }}>
          <div className="lbl">1 · How does the money travel?</div>
          <div style={{ display: "grid", gap: 8, marginTop: 8 }}>
            {modes.map((m) => (
              <button key={m.id} className={`opt sim-mode${mode === m.id ? " on" : ""}`} onClick={() => setMode(m.id)}>
                <b>{m.label}</b>
                <span className="mute small" style={{ display: "block", fontWeight: 400 }}>{m.blurb}</span>
              </button>
            ))}
          </div>

          <div className="lbl" style={{ marginTop: 20 }}>2 · Funds to transfer</div>
          <div className="stat" style={{ color: "var(--primary)" }}>{inrShort(amount)}</div>
          <input id="sim-amount" type="range" className="sim-range" min={0} max={100} value={aToS(amount)}
            onChange={(e) => setAmount(sToA(Number(e.target.value)))} aria-label="Funds to transfer" />
          <div className="row" style={{ justifyContent: "space-between" }}>
            <span className="mute small">₹1,000</span>
            <input type="number" style={{ width: 130 }} value={amount} min={AMIN} max={AMAX} step={1000}
              onChange={(e) => setAmount(Math.min(AMAX, Math.max(AMIN, Number(e.target.value) || AMIN)))} aria-label="Amount in rupees" />
            <span className="mute small">₹50 lakh</span>
          </div>
          <div className="row" style={{ marginTop: 6 }}>
            {[10_000, 100_000, 250_000, 1_000_000, 5_000_000].map((v) => (
              <button key={v} className="badge" style={{ cursor: "pointer" }} onClick={() => setAmount(v)}>{inrShort(v)}</button>
            ))}
          </div>

          {countSlider ? (
            <>
              <div className="lbl" style={{ marginTop: 20 }}>3 · {countSlider.label}: <b style={{ color: "var(--text)" }}>{countSlider.value}</b></div>
              <input type="range" className="sim-range" min={countSlider.min} max={countSlider.max} step={1} value={countSlider.value}
                onChange={(e) => countSlider.set(Number(e.target.value))} aria-label={countSlider.label} />
              <div className="row" style={{ justifyContent: "space-between" }}><span className="mute small">{countSlider.min}</span><span className="mute small">{countSlider.max}</span></div>
            </>
          ) : (
            <p className="mute small" style={{ marginTop: 16 }}>No path controls needed — there is no intermediary between origin and destination.</p>
          )}

          {mode === "tree" && (
            <>
              <div className="lbl" style={{ marginTop: 16 }}>Tree depth — levels of branching: <b style={{ color: "var(--text)" }}>{treeDepth}</b></div>
              <input type="range" className="sim-range" min={1} max={3} step={1} value={treeDepth}
                onChange={(e) => setTreeDepth(Number(e.target.value))} aria-label="Tree depth in levels" />
              <div className="row" style={{ justifyContent: "space-between" }}><span className="mute small">1 level</span><span className="mute small">3 levels</span></div>
              <p className="mute small">Not a straight line — each account splits the money to several more accounts, like branches, before everything recombines at the destination.</p>
            </>
          )}

          <div className="lbl" style={{ marginTop: 16 }}>Delay between each hop: <b style={{ color: "var(--text)" }}>{fmtDelay(delay)}</b></div>
          <input type="range" className="sim-range" min={0} max={100} value={dToS(delay)}
            onChange={(e) => setDelay(sToD(Number(e.target.value)))} aria-label="Delay between hops in hours" />
          <div className="row" style={{ justifyContent: "space-between" }}>
            <span className="mute small">15 min</span>
            <span className="mute small">Slower movement is harder to spot</span>
            <span className="mute small">48h</span>
          </div>

          <div className="lbl" style={{ marginTop: 16 }}>Each intermediary keeps: <b style={{ color: "var(--text)" }}>{retention}%</b>
            {mode === "direct" && <span className="mute"> (no intermediary on a direct path)</span>}</div>
          <input type="range" className="sim-range" min={0} max={30} step={1} value={retention} disabled={mode === "direct"}
            onChange={(e) => setRetention(Number(e.target.value))} aria-label="Percent each intermediary keeps" />
          <div className="row" style={{ justifyContent: "space-between" }}><span className="mute small">0% — forwards everything</span><span className="mute small">30%</span></div>

          <div className="lbl" style={{ marginTop: 16 }}>Repeat this pattern</div>
          <div className="seg" style={{ width: "fit-content" }} role="group" aria-label="Repeats">
            {[1, 2, 3, 4, 5].map((n) => (
              <button key={n} className={repeats === n ? "on" : ""} onClick={() => setRepeats(n)}>{n}×</button>
            ))}
          </div>
          <p className="mute small" style={{ marginTop: 8 }}>
            Repeating the same movement makes it much more visible — one pass can be innocent, a pattern cannot be ignored.
          </p>
          {busy && <p className="mute small">Scoring path…</p>}
          {err && <p className="err small">Simulator API unavailable ({err}). Start it with <code>./run.sh api</code>.</p>}
        </section>

        {/* ---------- simulation + prediction ---------- */}
        <div style={{ display: "grid", gap: 14, alignContent: "start" }}>
          <section className="card" style={{ padding: 18 }}>
            <div className="row" style={{ justifyContent: "space-between" }}>
              <div>
                <h2 style={{ margin: 0 }}>{meta.label}</h2>
                <p className="mute small" style={{ margin: "2px 0 0" }}>
                  {inr(amount)} starting at the origin{res && <> · {res.metrics.accounts} accounts · {res.metrics.transfers} transfers</>}
                </p>
              </div>
              <div className="row">
                <button className="btn-primary" disabled={!res || playing} onClick={() => { if (active >= nTx - 1) setActive(-1); setPlaying(true); }}>
                  {playing ? "Playing…" : active >= 0 ? "Continue" : "▶ Play transfer"}
                </button>
                <button className="btn" disabled={!res} onClick={() => { setPlaying(false); setActive(-1); }}>Reset</button>
              </div>
            </div>

            {res ? (
              <>
                <svg viewBox={`0 0 1000 ${svgH}`} style={{ width: "100%", height: "auto", display: "block" }} role="img" aria-label="Simulated fund path">
                  <defs>
                    <marker id="arr" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
                      <path d="M0,0 L10,5 L0,10 z" fill="#14565e" />
                    </marker>
                    <marker id="arrHot" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
                      <path d="M0,0 L10,5 L0,10 z" fill="#b02a2e" />
                    </marker>
                  </defs>
                  {res.edges.map((e) => {
                    const a = pos[e.source], b = pos[e.target];
                    if (!a || !b) return null;
                    const hot = activeTx && activeTx.source === e.source && activeTx.destination === e.target;
                    const done = active >= 0 && res.transactions.slice(0, active + 1).some((t) => t.source === e.source && t.destination === e.target);
                    return (
                      <g key={`${e.source}->${e.target}`}>
                        <line x1={a.x} y1={a.y} x2={b.x} y2={b.y} stroke={hot ? "#b02a2e" : done ? "#14565e" : "#c4d2cd"}
                          strokeWidth={hot ? 5 : 3} markerEnd={`url(#${hot ? "arrHot" : "arr"})`}
                          className={hot ? "sim-edge-hot" : undefined} />
                        <text x={(a.x + b.x) / 2} y={(a.y + b.y) / 2 - 10} textAnchor="middle" fontSize="17" fontWeight={700}
                          fill={hot ? "#b02a2e" : "#52707e"}>
                          {inrShort(e.amount)}{e.count > 1 ? ` ×${e.count}` : ""}
                        </text>
                      </g>
                    );
                  })}
                  {res.accounts.map((a) => {
                    const p = pos[a.id]; if (!p) return null;
                    const isDest = a.role === "destination";
                    const r = isDest ? nodeR + 4 : nodeR;
                    const small = maxRows > 6;
                    return (
                      <g key={a.id}>
                        <circle cx={p.x} cy={p.y} r={r} fill="#fff" stroke={riskColor(a.score)} strokeWidth={a.inflow && a.outflow ? 5 : 3} />
                        <text x={p.x} y={p.y - 2} textAnchor="middle" fontSize={small ? 15 : 19} fontWeight={800} fill="#22303e">{a.id}</text>
                        <text x={p.x} y={p.y + (small ? 15 : 20)} textAnchor="middle" fontSize={small ? 11 : 14} fill="#68788a">{a.role}</text>
                        <text x={p.x} y={p.y + r + 24} textAnchor="middle" fontSize={small ? 14 : 17} fontWeight={700} fill="#14565e">
                          {inrShort(balances.get(a.id) ?? a.initial_balance)}
                        </text>
                        <text x={p.x} y={p.y + r + 42} textAnchor="middle" fontSize="12" fill="#68788a">balance</text>
                      </g>
                    );
                  })}
                </svg>
                <p className="mute small" style={{ margin: "2px 0 0" }}>
                  {activeTx
                    ? <>Step {active + 1} of {nTx}: <b style={{ color: "var(--text)" }}>{activeTx.source} → {activeTx.destination}</b> · {inr(activeTx.amount)} · {fmtTime(activeTx.timestamp)}</>
                    : "Press play to move the funds hop by hop. Balances update as each transfer lands."}
                </p>
              </>
            ) : err ? (
              <p className="err" style={{ marginTop: 12 }}>
                Simulator unavailable ({err}). The API server may be running older code than this page —
                restart it with <code>./run.sh api</code>, then refresh.
              </p>
            ) : <p className="mute" style={{ marginTop: 12 }}>Waiting for the simulator API…</p>}
          </section>

          {res && pred && (
            <>
              <section className="card" style={{ padding: 18 }}>
                <div className="row" style={{ justifyContent: "space-between", alignItems: "flex-start" }}>
                  <div>
                    <div className="lbl">Money-mule path prediction</div>
                    <div className="row" style={{ alignItems: "baseline", gap: 12 }}>
                      <span className="bignum" style={{ color: riskColor(pred.score) }}>{Math.round(pred.score)}</span>
                      <span className="mute">/ 100</span>
                      <span className={`pill ${bandCls}`}>{pred.band}</span>
                    </div>
                    <p style={{ margin: "6px 0 0", maxWidth: 560 }}>{pred.verdict}</p>
                  </div>
                  <div className="tiles" style={{ margin: 0, minWidth: 260 }}>
                    <div className="tile"><div className="k">Reaches destination</div><div className="v" style={{ fontSize: 17 }}>{inrShort(res.metrics.delivered_to_destination)}</div></div>
                    <div className="tile"><div className="k">Kept by intermediaries</div><div className="v" style={{ fontSize: 17 }}>{inrShort(res.metrics.retained_by_intermediaries)}</div></div>
                    <div className="tile"><div className="k">Longest linked chain</div><div className="v" style={{ fontSize: 17 }}>{res.metrics.longest_chain_hops} hop{res.metrics.longest_chain_hops === 1 ? "" : "s"}</div></div>
                    <div className="tile"><div className="k">Time held before forwarding</div><div className="v" style={{ fontSize: 17 }}>{res.metrics.median_dwell_hours !== null ? `${res.metrics.median_dwell_hours}h` : "—"}</div></div>
                  </div>
                </div>
                <div className="sim-gauge" aria-label={`Score ${pred.score} of 100`}>
                  <i style={{ left: `${pred.score}%` }} />
                </div>
                <div className="row" style={{ justifyContent: "space-between", marginTop: 4 }}>
                  <span className="mute small">Low</span><span className="mute small">Needs review</span><span className="mute small">High priority</span>
                </div>
                <div style={{ marginTop: 12 }}>
                  {Object.entries(pred.components).map(([k, c]) => (
                    <div className="comprow" key={k}>
                      <span className="k" style={{ width: 230 }}>{COMP_LABEL[k] ?? k}</span>
                      <span className="bar"><i style={{ width: `${c.score}%`, background: riskColor(c.score) }} /></span>
                      <span className="v" style={{ color: riskColor(c.score), fontWeight: 600 }}>{signalWord(c.score)}</span>
                    </div>
                  ))}
                </div>
              </section>

              <section className="card" style={{ padding: 18 }}>
                <h2 style={{ marginTop: 0 }}>Same {inrShort(amount)}, every path</h2>
                <p className="mute small" style={{ marginTop: 0 }}>Only the route changes (same amount, retention and delay). Click a path to load it above.</p>
                {compare.map((c) => (
                  <div key={c.mode} className="comprow" style={{ cursor: "pointer" }} onClick={() => setMode(c.mode)} title={`Load ${c.label}`}>
                    <span className="k" style={{ width: 190, color: c.mode === mode ? "var(--primary)" : undefined, fontWeight: c.mode === mode ? 700 : 400 }}>{c.label}</span>
                    <span className="bar"><i style={{ width: `${c.score}%`, background: riskColor(c.score) }} /></span>
                    <span className="v"><b style={{ color: riskColor(c.score) }}>{Math.round(c.score)}</b> · {c.band}</span>
                  </div>
                ))}
              </section>

              <div style={{ marginTop: 0 }}>
                <section className="card" style={{ padding: 18 }}>
                  <h2 style={{ marginTop: 0 }}>Accounts in this simulation</h2>
                  <table>
                    <thead><tr><th>Account</th><th className="r" style={{ textAlign: "right" }}>Received</th><th style={{ textAlign: "right" }}>Sent</th><th style={{ textAlign: "right" }}>Kept</th><th style={{ textAlign: "right" }}>Score</th></tr></thead>
                    <tbody>
                      {res.accounts.map((a) => (
                        <tr key={a.id}>
                          <td><b>{a.id}</b> <span className="mute small">{a.label}</span></td>
                          <td style={{ textAlign: "right" }}>{a.inflow ? inrShort(a.inflow) : "—"}</td>
                          <td style={{ textAlign: "right" }}>{a.outflow ? inrShort(a.outflow) : "—"}</td>
                          <td style={{ textAlign: "right" }}>{a.retained ? inrShort(a.retained) : "—"}</td>
                          <td style={{ textAlign: "right", color: riskColor(a.score), fontWeight: 700 }}>{Math.round(a.score)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                  <p className="mute small">Accounts that pass funds on score highest; the origin and destination score lower — they start and end the pattern rather than passing money through.</p>
                </section>
              </div>
            </>
          )}
        </div>
      </div>
      <p className="mute small" style={{ marginTop: 14 }}>
        This is a simulation with fictional accounts and amounts — no real money or accounts are involved.
        The assessment describes the pattern for review; it never proves wrongdoing.
      </p>
    </main>
  );
}
