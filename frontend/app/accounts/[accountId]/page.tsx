"use client";
import { use, useCallback, useEffect, useMemo, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useAnalysis } from "@/components/AnalysisContext";
import { useAdmin } from "@/components/AdminContext";
import {
  api, msg,
  type AccountCard, type AccountTransactions, type ControlRow,
} from "@/lib/api";
import { fmtDayTime } from "@/lib/format";
import { HIGH, REVIEW, inr, riskColor } from "@/lib/risk";

const COMPONENT_META = [
  { k: "Sg" as const, name: "Network position", color: "#1d2b3a" },
  { k: "Sb" as const, name: "Unusual behaviour", color: "#155e63" },
  { k: "St" as const, name: "Fast pass-through", color: "#5b8a99" },
  { k: "Sf" as const, name: "Forwarding chain", color: "#a8c3cc" },
];

/** TAMR weight from the API (backend tamr.W is the single source of truth). */
const weightOf = (card: AccountCard, k: (typeof COMPONENT_META)[number]["k"]) =>
  card.weights?.[k] ?? (card.components[k].score > 0 ? card.components[k].weighted / card.components[k].score : 0);
const STATUS_TEXT: Record<string, string> = {
  held: "Flagged for hold in TRACE — a recorded review flag, not a bank freeze.",
  risk_reported: "Reported as high-risk by an admin (TRACE-internal flag).",
  released: "Admin hold released.",
};

export default function AccountIntelligence({ params }: { params: Promise<{ accountId: string }> }) {
  const acct = decodeURIComponent(use(params).accountId);
  const { current } = useAnalysis();
  const { admin, token } = useAdmin();
  const router = useRouter();
  const aid = current?.analysis_id ?? null;

  const [card, setCard] = useState<AccountCard | null>(null);
  const [history, setHistory] = useState<AccountTransactions | null>(null);
  const [members, setMembers] = useState<Set<string> | null>(null);
  const [control, setControl] = useState<ControlRow | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<string | null>(null);

  const loadControls = useCallback(async () => {
    if (!aid) return;
    try {
      const rows = await api.controls(aid);
      setControl(rows.find((c) => c.account_id === acct) ?? null);
    } catch { /* best-effort (needs PostgreSQL) */ }
  }, [aid, acct]);

  useEffect(() => {
    setCard(null); setHistory(null); setMembers(null); setControl(null); setError(null); setNote(null);
    if (!aid) { setLoading(false); return; }
    let alive = true;
    setLoading(true);
    Promise.all([api.account(aid, acct), api.accountTransactions(aid, acct, 200)])
      .then(([c, h]) => {
        if (!alive) return;
        setCard(c); setHistory(h);
        if (c.network_id) {
          api.network(aid, c.network_id)
            .then((d) => alive && setMembers(new Set(d.accounts.map((a) => a.account_id))))
            .catch(() => alive && setMembers(null));
        }
      })
      .catch((e) => alive && setError(msg(e)))
      .finally(() => alive && setLoading(false));
    loadControls();
    return () => { alive = false; };
  }, [aid, acct, loadControls]);

  const act = async (kind: "hold" | "release" | "risk" | "holdTx", txId?: string) => {
    if (!aid) return;
    if (!token) { setNote("Log in as Admin (in the sidebar) to use admin controls."); return; }
    setBusy(true); setNote(null); setError(null);
    try {
      if (kind === "hold") await api.holdAccount(token, aid, acct, reason);
      if (kind === "release") await api.releaseAccount(token, aid, acct, reason);
      if (kind === "risk") await api.reportRisk(token, aid, acct, reason);
      if (kind === "holdTx" && txId) await api.holdTransaction(token, aid, txId, reason);
      setNote("Recorded in TRACE (audit-logged). This does not stop any real bank transfer.");
      await loadControls();
    } catch (e) {
      setError(msg(e));
    } finally {
      setBusy(false);
    }
  };

  const openCase = async () => {
    if (!aid || !card?.network_id) return;
    setBusy(true); setError(null);
    try {
      const c = await api.openCase(aid, card.network_id);
      router.push(`/investigations/${c.id}`);
    } catch (e) {
      setError(msg(e));
    } finally {
      setBusy(false);
    }
  };

  const asc = useMemo(() => (history ? [...history.transactions].reverse() : []), [history]);
  const internal = useMemo(
    () => (members ? asc.filter((t) => members.has(t.source) && members.has(t.destination)) : asc),
    [asc, members],
  );
  const pairs = useMemo(() => {
    const used = new Set<number>();
    const out: { inn: (typeof internal)[number]; out: (typeof internal)[number]; hours: number }[] = [];
    internal.forEach((t, i) => {
      if (t.direction !== "incoming") return;
      const j = internal.findIndex((o, k) => k > i && o.direction === "outgoing" && !used.has(k));
      if (j >= 0) {
        used.add(j);
        const o = internal[j];
        out.push({ inn: t, out: o, hours: (new Date(o.timestamp ?? "").getTime() - new Date(t.timestamp ?? "").getTime()) / 3600000 });
      }
    });
    return out;
  }, [internal]);

  if (!aid) return <main className="page"><p className="mute">Select an analysis first (in the sidebar), then open an account.</p></main>;
  if (loading) return <main className="page"><p className="mute">Loading account…</p></main>;
  if (error && !card) return <main className="page"><p className="err">{error}</p><Link className="lnk" href="/accounts">← all accounts</Link></main>;
  if (!card) return null;

  const heldTx = control?.status === "held" ? control.transaction_id : null;
  const band = card.risk >= HIGH ? "high priority" : card.risk >= REVIEW ? "needs review" : "watch";
  const totalWeighted = COMPONENT_META.reduce((s, m) => s + card.components[m.k].weighted, 0) || 1;

  return (
    <main className="page">
      <p className="mute small" style={{ margin: "0 0 2px" }}>
        <Link className="lnk" href="/accounts">Accounts</Link> / {card.network_id ?? "—"}
      </p>
      <div className="extop">
        <h1 style={{ fontSize: 30 }}>{acct}</h1>
        <div style={{ display: "flex", flexDirection: "column", alignItems: "flex-end", gap: 6 }}>
          <div className="row">
            <button disabled={busy} onClick={() => act("hold")}>Flag for hold</button>
            <button className="btn-primary" disabled={busy || !card.network_id} onClick={openCase}
              title={card.network_id ? `Open a case on ${card.network_id}` : "This account is not in a detected network"}>
              Open case
            </button>
          </div>
          <span className="mute small">A flag is recorded in TRACE only. It does not stop bank transfers.</span>
        </div>
      </div>
      {error && <p className="err">{error}</p>}
      {note && <p className="mute small">{note}</p>}

      {control && control.status !== "released" && (
        <div className={`banner ${control.status}`}>
          <b>{control.status === "held" ? "Flagged for hold" : "Reported as high-risk"}</b> — {STATUS_TEXT[control.status]}
          {control.transaction_id && <> Specific transfer: <code>{control.transaction_id}</code>.</>}
          {control.updated_by && <> By {control.updated_by}.</>}
          {control.reason && <> Reason: {control.reason}</>}
        </div>
      )}

      {admin && (
        <div className="row" style={{ margin: "10px 0" }}>
          <input placeholder="Reason (optional, recorded)" value={reason} onChange={(e) => setReason(e.target.value)} style={{ minWidth: 240 }} />
          <button disabled={busy} onClick={() => act("risk")}>Report as risk</button>
          <button disabled={busy || !control || control.status === "released"} onClick={() => act("release")}>Release hold</button>
        </div>
      )}

      <div className="cols" style={{ alignItems: "start" }}>
        <section className="card">
          <div><span className="bignum" style={{ color: riskColor(card.risk) }}>{Math.round(card.risk)}</span>{" "}
            <span className="mute">of 100, {band}</span></div>
          <div className="stackbar">
            {COMPONENT_META.map((m) => (
              <i key={m.k} style={{ width: `${(100 * card.components[m.k].weighted) / totalWeighted}%`, background: m.color }} />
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
          {history && (
            <div style={{ marginTop: 12 }}>
              <div className="field"><span className="k">Incoming volume</span><span>{inr(history.totals.incoming_volume)} · {history.totals.incoming_count} transfers</span></div>
              <div className="field"><span className="k">Outgoing volume</span><span>{inr(history.totals.outgoing_volume)} · {history.totals.outgoing_count} transfers</span></div>
              <div className="field"><span className="k">Community</span><span>{card.community ?? "n/a"}</span></div>
            </div>
          )}
        </section>

        <section className="card">
          <h2>Why it was flagged</h2>
          {card.factors.length ? card.factors.map((f) => <div className="factorrow" key={f}>{f}</div>) : <p className="mute">No single dominant factor</p>}
          <p className="mute small" style={{ marginTop: 12 }}>
            Chain evidence: <code>{card.chain_evidence_tx_ids.join(", ") || "—"}</code><br />
            Cycle evidence: <code>{card.cycle_evidence_tx_ids.join(", ") || "—"}</code>
          </p>
        </section>
      </div>

      <div className="cols" style={{ alignItems: "start" }}>
        <section className="card">
          <h2>How quickly money left</h2>
          <p className="mute small" style={{ marginTop: 0 }}>Each payment in, with the next payment out{members ? " (within the network)" : ""}</p>
          {pairs.length ? pairs.slice(0, 8).map((p) => (
            <div className="pairrow" key={p.inn.transaction_id}>
              <div>
                <div>{inr(p.inn.amount)} in</div>
                <div className="when">{fmtDayTime(p.inn.timestamp)}</div>
              </div>
              <div className="pairline"><span>{p.hours < 48 ? `${p.hours.toFixed(1)} hours later` : `${(p.hours / 24).toFixed(1)} days later`}</span></div>
              <div style={{ textAlign: "right" }}>
                <div>{inr(p.out.amount)} out</div>
                <div className="when">{fmtDayTime(p.out.timestamp)}</div>
              </div>
            </div>
          )) : <p className="mute">No incoming-then-outgoing pairs in these transfers.</p>}
          {pairs.length > 8 && <p className="mute small">Showing first 8 of {pairs.length} pairs.</p>}
        </section>

        <section className="card">
          <h2>{members ? "Transfers within the network" : "Transfers"}</h2>
          {!internal.length ? (
            <p className="mute">No transfers recorded for this account in the selected analysis.</p>
          ) : (
            <table>
              <thead><tr><th>When</th><th>Counterparty</th><th style={{ textAlign: "right" }}>Amount</th><th>Reference</th>{admin && <th>Admin</th>}</tr></thead>
              <tbody>
                {internal.map((t) => (
                  <tr key={t.transaction_id}>
                    <td className="mute" style={{ whiteSpace: "nowrap" }}>{fmtDayTime(t.timestamp)}</td>
                    <td>{t.direction === "incoming" ? <>Received from <b>{t.source}</b></> : <>Sent to <b>{t.destination}</b></>}</td>
                    <td style={{ textAlign: "right", fontWeight: 700 }}>{t.direction === "incoming" ? "+" : "−"}{inr(t.amount)}</td>
                    <td><code>{t.transaction_id}</code></td>
                    {admin && (
                      <td>
                        {heldTx === t.transaction_id
                          ? <span className="badge on">held</span>
                          : <button disabled={busy} onClick={() => act("holdTx", t.transaction_id)}>Hold</button>}
                      </td>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </section>
      </div>
    </main>
  );
}
