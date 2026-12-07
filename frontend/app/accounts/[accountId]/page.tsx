"use client";
import { use, useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useAnalysis } from "@/components/AnalysisContext";
import { useAdmin } from "@/components/AdminContext";
import {
  api, msg,
  type AccountCard, type AccountTransactions, type ControlRow,
} from "@/lib/api";
import { inr, riskColor } from "@/lib/risk";

const COMPONENTS = ["Sg", "Sb", "St", "Sf"] as const;
const STATUS_TEXT: Record<string, string> = {
  held: "On admin hold in TRACE — a recorded review flag, not a bank freeze.",
  risk_reported: "Reported as high-risk by an admin (TRACE-internal flag).",
  released: "Admin hold released.",
};

export default function AccountIntelligence({ params }: { params: Promise<{ accountId: string }> }) {
  const acct = decodeURIComponent(use(params).accountId);
  const { current } = useAnalysis();
  const { admin, token } = useAdmin();
  const aid = current?.analysis_id ?? null;

  const [card, setCard] = useState<AccountCard | null>(null);
  const [history, setHistory] = useState<AccountTransactions | null>(null);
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
    } catch { /* control status is best-effort (needs PostgreSQL) */ }
  }, [aid, acct]);

  useEffect(() => {
    setCard(null); setHistory(null); setControl(null); setError(null); setNote(null);
    if (!aid) { setLoading(false); return; }
    let alive = true;
    setLoading(true);
    Promise.all([api.account(aid, acct), api.accountTransactions(aid, acct, 50)])
      .then(([c, h]) => { if (alive) { setCard(c); setHistory(h); } })
      .catch((e) => alive && setError(msg(e)))
      .finally(() => alive && setLoading(false));
    loadControls();
    return () => { alive = false; };
  }, [aid, acct, loadControls]);

  const act = async (kind: "hold" | "release" | "risk" | "holdTx", txId?: string) => {
    if (!aid || !token) return;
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

  if (!aid) return <main className="page"><p className="mute">Select an analysis first (top-right picker), then open an account.</p></main>;
  if (loading) return <main className="page"><p className="mute">Loading account…</p></main>;
  if (error && !card) return <main className="page"><p className="err">{error}</p><Link className="lnk" href="/accounts">← all accounts</Link></main>;
  if (!card) return null;

  const heldTx = control?.status === "held" ? control.transaction_id : null;

  return (
    <main className="page">
      <Link className="lnk small" href="/accounts">← Account Intelligence</Link>
      <h1>
        Account {acct}{" "}
        <span className="badge" style={{ color: riskColor(card.risk) }}>risk {card.risk.toFixed(1)}</span>
      </h1>
      <p className="mute small">Analysis <code>{aid}</code> · community {card.community ?? "n/a"} · scores rank accounts for review, not findings of wrongdoing.</p>
      {error && <p className="err">{error}</p>}

      {control && control.status !== "released" && (
        <div className={`banner ${control.status}`}>
          <b>{control.status === "held" ? "Held for review" : "Reported as high-risk"}</b> — {STATUS_TEXT[control.status]}
          {control.transaction_id && <> Specific transfer on hold: <code>{control.transaction_id}</code>.</>}
          {control.updated_by && <> By {control.updated_by}.</>}
          {control.reason && <> Reason: {control.reason}</>}
        </div>
      )}

      <section className="card">
        <h2 className="lbl">Admin controls</h2>
        {admin ? (
          <>
            <div className="row">
              <input placeholder="Reason (optional, recorded)" value={reason} onChange={(e) => setReason(e.target.value)} style={{ minWidth: 240 }} />
              <button className="btn" disabled={busy} onClick={() => act("hold")}>Hold account</button>
              <button disabled={busy} onClick={() => act("risk")}>Report as risk</button>
              <button disabled={busy || !control || control.status === "released"} onClick={() => act("release")}>Release hold</button>
            </div>
            {note && <p className="mute small">{note}</p>}
            <p className="mute small">TRACE-internal flags only, audit-logged on every change. Individual transfers can be held using the button in each transaction row below.</p>
          </>
        ) : (
          <p className="mute">You are browsing without admin rights. Use <b>Admin login</b> (top-right) to hold an account/transfer or report it as risk.</p>
        )}
      </section>

      <div className="cols">
        <section className="card">
          <h2 className="lbl">Risk components (TAMR)</h2>
          {COMPONENTS.map((k) => (
            <div className="comprow" key={k}>
              <span className="k">{k}</span>
              <span className="bar"><i style={{ width: `${Math.min(100, card.components[k].score)}%`, background: riskColor(card.components[k].score) }} /></span>
              <span className="v">{card.components[k].score.toFixed(1)} <span className="mute">(+{card.components[k].weighted.toFixed(1)})</span></span>
            </div>
          ))}
          <h2 className="lbl">Why flagged</h2>
          <ul>{card.factors.length ? card.factors.map((f) => <li key={f}>{f}</li>) : <li className="mute">No single dominant factor</li>}</ul>
          <h2 className="lbl">Chain evidence</h2>
          <code>{card.chain_evidence_tx_ids.join(", ") || "—"}</code>
          <h2 className="lbl">Cycle evidence</h2>
          <code>{card.cycle_evidence_tx_ids.join(", ") || "—"}</code>
        </section>

        <section className="card">
          <h2 className="lbl">Volume (full history)</h2>
          {history ? (
            <div className="grid" style={{ marginTop: 0 }}>
              <div><div className="mute small">Incoming</div><div className="stat">{inr(history.totals.incoming_volume)}</div><div className="mute small">{history.totals.incoming_count} transfers</div></div>
              <div><div className="mute small">Outgoing</div><div className="stat">{inr(history.totals.outgoing_volume)}</div><div className="mute small">{history.totals.outgoing_count} transfers</div></div>
            </div>
          ) : <p className="mute">Transaction history unavailable for this analysis.</p>}
          {history && <p className="mute small">Showing latest {history.count} transfers below.</p>}
        </section>
      </div>

      <h2 className="lbl">Transaction history</h2>
      {!history || !history.transactions.length ? (
        <p className="mute">No transactions recorded for this account in the selected analysis.</p>
      ) : (
        <table>
          <thead>
            <tr><th>Time</th><th>Transaction</th><th>From → To</th><th style={{ textAlign: "right" }}>Amount</th><th>Type / Channel</th>{admin && <th>Admin</th>}</tr>
          </thead>
          <tbody>
            {history.transactions.map((t) => (
              <tr key={t.transaction_id}>
                <td className="mute">{(t.timestamp ?? "").replace("T", " ").slice(0, 19)}</td>
                <td><code>{t.transaction_id}</code></td>
                <td>{t.direction === "outgoing" ? "→" : "←"} {t.source} → {t.destination}</td>
                <td style={{ textAlign: "right" }}>{inr(t.amount)}</td>
                <td className="mute">{t.transaction_type} / {t.channel}</td>
                {admin && (
                  <td>
                    {heldTx === t.transaction_id
                      ? <span className="badge on">held</span>
                      : <button disabled={busy} onClick={() => act("holdTx", t.transaction_id)}>Hold tx</button>}
                  </td>
                )}
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </main>
  );
}
