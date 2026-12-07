"use client";
import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useAnalysis } from "@/components/AnalysisContext";
import { useAdmin } from "@/components/AdminContext";
import {
  api, msg,
  type AdminQueueRow, type ComplaintRow, type NetworkDetail,
} from "@/lib/api";
import { inr, riskColor } from "@/lib/risk";

export default function AdminQueuePage() {
  const { current } = useAnalysis();
  const { admin, token } = useAdmin();
  const aid = current?.analysis_id ?? null;

  const [rows, setRows] = useState<AdminQueueRow[]>([]);
  const [minRisk, setMinRisk] = useState(50);
  const [sel, setSel] = useState<AdminQueueRow | null>(null);
  const [detail, setDetail] = useState<NetworkDetail | null>(null);
  const [complaint, setComplaint] = useState<ComplaintRow | null>(null);
  const [checks, setChecks] = useState<Record<string, boolean>>({});
  const [notes, setNotes] = useState("");
  const [extRef, setExtRef] = useState("");
  const [loading, setLoading] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [info, setInfo] = useState<string | null>(null);

  const loadQueue = useCallback(async () => {
    if (!token || !aid) return;
    setLoading(true); setError(null);
    try {
      const list = await api.adminQueue(token, aid, minRisk);
      setRows(list);
      setSel((cur) => list.find((r) => r.network_id === cur?.network_id) ?? list[0] ?? null);
    } catch (e) {
      setError(msg(e));
    } finally {
      setLoading(false);
    }
  }, [token, aid, minRisk]);

  useEffect(() => { if (admin && token && aid) loadQueue(); }, [admin, token, aid, loadQueue]);

  const openNetwork = useCallback(async (row: AdminQueueRow) => {
    if (!aid || !token) return;
    setSel(row); setDetail(null); setComplaint(null); setError(null); setInfo(null);
    try {
      setDetail(await api.network(aid, row.network_id));
    } catch (e) {
      setError(msg(e));
    }
    try {
      setComplaint(await api.latestComplaint(token, aid, row.network_id));
    } catch {
      setComplaint(null); // no complaint generated yet
    }
  }, [aid, token]);

  useEffect(() => { if (sel) openNetwork(sel); }, [sel?.network_id]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    setChecks(complaint?.checklist ?? {});
    setNotes(complaint?.verification_notes ?? "");
    setExtRef("");
  }, [complaint?.id]); // eslint-disable-line react-hooks/exhaustive-deps

  if (!admin) {
    return (
      <main className="page">
        <h1>Admin queue</h1>
        <section className="card" style={{ maxWidth: 640 }}>
          <p style={{ marginTop: 0 }}>
            This workspace is for bank admin employees. It shows <b>only the networks the model
            has flagged as likely mule networks</b> — not the full transaction graph.
          </p>
          <p className="mute" style={{ marginBottom: 0 }}>
            Log in with <b>Admin login</b> in the sidebar to hold a flagged network, generate the
            self-attention complaint report, cross-verify it, and file it to Cyber Crime.
            Browsing, accounts and cases need no login.
          </p>
        </section>
      </main>
    );
  }

  if (!aid) return <main className="page"><p className="mute">No analysis selected.</p></main>;

  const run = async (fn: () => Promise<void>, ok?: string) => {
    setBusy(true); setError(null); setInfo(null);
    try {
      await fn();
      if (ok) setInfo(ok);
    } catch (e) {
      setError(msg(e));
    } finally {
      setBusy(false);
    }
  };

  const doHold = (release: boolean) => {
    if (!token || !sel) return;
    const verb = release ? "Release" : "Hold (stop in TRACE)";
    if (!window.confirm(`${verb} all accounts in ${sel.network_id}?`)) return;
    run(async () => {
      if (release) await api.releaseNetwork(token, aid, sel.network_id, "released after admin review");
      else await api.holdNetwork(token, aid, sel.network_id, "flagged mule network — held pending admin verification");
      await loadQueue();
    }, release ? "Network released." : "Network held in TRACE. It does not freeze any real bank account.");
  };

  const doGenerate = () => {
    if (!token || !sel) return;
    run(async () => {
      const c = await api.generateComplaint(token, aid, sel.network_id);
      setComplaint(c);
      await loadQueue();
    }, "Draft complaint generated from the model prediction. Cross-verify it below before filing.");
  };

  const report = complaint?.report ?? null;
  const checklist = report?.verification_checklist ?? [];
  const allChecked = checklist.length > 0 && checklist.every((c) => checks[c.key]);

  const doVerify = (decision: "verified" | "rejected") => {
    if (!token || !complaint) return;
    run(async () => {
      const c = await api.verifyComplaint(token, complaint.id, { decision, notes: notes || undefined, checklist: checks });
      setComplaint(c);
      await loadQueue();
    }, decision === "verified" ? "Report verified. It can now be filed to Cyber Crime." : "Report rejected and recorded.");
  };

  const doFile = () => {
    if (!token || !complaint) return;
    if (!window.confirm(`File complaint for ${complaint.network_id} against account ${complaint.primary_subject_account_id} to Cyber Crime?`)) return;
    run(async () => {
      const c = await api.fileComplaint(token, complaint.id, extRef || undefined, notes || undefined);
      setComplaint(c);
      await loadQueue();
    }, "Complaint filed. Download the complaint pack and submit it on the Cyber Crime portal (or to the bank's nodal cell); TRACE only records it.");
  };

  const downloadPack = async () => {
    if (!token || !complaint) return;
    await run(async () => {
      const text = await api.complaintReportText(token, complaint.id);
      const url = URL.createObjectURL(new Blob([text], { type: "text/markdown" }));
      const a = document.createElement("a");
      a.href = url;
      a.download = `cyber-complaint-${complaint.network_id}.md`;
      a.click();
      URL.revokeObjectURL(url);
    });
  };

  return (
    <main className="page">
      <div className="extop">
        <div>
          <h1>Admin queue — flagged mule networks</h1>
          <p className="mute" style={{ margin: "2px 0 0" }}>
            Only networks the model flagged (risk ≥ {minRisk}) are listed. Hold a network to stop it in
            TRACE, generate the attention report, cross-verify it, then file the complaint.
          </p>
          {error && <p className="err">{error}</p>}
          {info && <p className="mute small">{info}</p>}
        </div>
        <div className="row">
          <label className="mute small">Min risk{" "}
            <select value={minRisk} onChange={(e) => setMinRisk(Number(e.target.value))}>
              {[0, 50, 70].map((v) => <option key={v} value={v}>{v}</option>)}
            </select>
          </label>
          <button onClick={() => loadQueue()} disabled={loading}>Refresh</button>
        </div>
      </div>

      {loading && !rows.length ? <p className="mute">Loading flagged networks…</p> : !rows.length ? (
        <section className="card"><p className="mute" style={{ margin: 0 }}>No flagged networks at or above risk {minRisk} in this analysis.</p></section>
      ) : (
        <div style={{ display: "grid", gridTemplateColumns: "340px 1fr", gap: 14, alignItems: "start", marginTop: 12 }}>
          <div style={{ display: "grid", gap: 10 }}>
            {rows.map((r) => (
              <section key={r.network_id} className="card" style={{ padding: 14, outline: sel?.network_id === r.network_id ? "2px solid #14565e" : undefined }}>
                <div className="row" style={{ justifyContent: "space-between" }}>
                  <button className="lnk" style={{ border: 0, background: "none", padding: 0, fontWeight: 700, backgroundColor: "transparent" }}
                    onClick={() => openNetwork(r)}>{r.network_id}</button>
                  <b style={{ color: riskColor(r.risk) }}>{Math.round(r.risk)}</b>
                </div>
                <p className="mute small" style={{ margin: "6px 0" }}>
                  {r.size} accounts · {inr(r.internal_volume ?? 0)} inside · {r.internal_transfers} transfers<br />
                  Held {r.controls_summary.held ?? 0} · reported {r.controls_summary.risk_reported ?? 0} · filed {r.controls_summary.complaint_filed ?? 0}
                </p>
                {r.latest_complaint && (
                  <span className="badge on">complaint: {r.latest_complaint.status}{r.latest_complaint.complaint_ref ? ` · ${r.latest_complaint.complaint_ref}` : ""}</span>
                )}
              </section>
            ))}
          </div>

          <div style={{ display: "grid", gap: 14 }}>
            {!sel ? <p className="mute">Select a flagged network.</p> : (
              <>
                <section className="card">
                  <h2>{sel.network_id} — admin actions</h2>
                  <p className="mute small" style={{ marginTop: 0 }}>
                    Primary subject (highest model risk): <b>{sel.primary_subject_account_id}</b> ·{" "}
                    {detail ? `${detail.size} accounts, ${inr(detail.internal_volume)} between them. ` : ""}
                    Holding stops the network <b>inside TRACE only</b> — real-world action needs the bank / cyber cell on a filed complaint.
                  </p>
                  <div className="row">
                    <button className="btn-primary" disabled={busy} onClick={() => doHold(false)}>Hold network (stop in TRACE)</button>
                    <button disabled={busy} onClick={() => doHold(true)}>Release network</button>
                    <button disabled={busy} onClick={doGenerate}>Generate attention complaint report</button>
                    <Link className="btn" href={`/explorer#${sel.network_id}`} style={{ padding: "7px 13px", borderRadius: 6, border: "1px solid #ccd4cf", background: "#fff", fontWeight: 600 }}>Open in Networks</Link>
                  </div>
                  {detail && (
                    <p className="mute small" style={{ marginBottom: 0 }}>
                      Accounts: {detail.accounts.slice(0, 8).map((a) => `${a.account_id} (${Math.round(a.risk)})`).join(", ")}
                      {detail.accounts.length > 8 ? " …" : ""}
                    </p>
                  )}
                </section>

                {complaint && report && (
                  <>
                    <section className="card">
                      <div className="row" style={{ justifyContent: "space-between" }}>
                        <h2 style={{ margin: 0 }}>Complaint report — {complaint.status}</h2>
                        <span className="pill review">{complaint.status}</span>
                      </div>
                      <p style={{ fontSize: 15, lineHeight: 1.55 }}>{report.summary}</p>
                      <p className="mute small">
                        Model: {report.model.kind}, {report.model.layers} layer · {report.model.heads} heads ·{" "}
                        {report.model.trained_on_labelled_complaints ? "trained on labelled complaints" : "deterministic, not trained on labelled complaints"}.
                        Primary subject account: <b>{report.primary_subject_account_id}</b> (confirm the holder from KYC — mules may be victims, the scammer is usually further upstream).
                      </p>
                      <button disabled={busy} onClick={downloadPack}>Download complaint pack (.md)</button>
                      {complaint.complaint_ref && (
                        <p className="mute small">Filed as <b>{complaint.complaint_ref}</b> by {complaint.filed_by} at {(complaint.filed_at ?? "").replace("T", " ").slice(0, 19)}. Accounts in this network are marked complaint_filed in TRACE.</p>
                      )}
                    </section>

                    <section className="card">
                      <h2>Accounts by attention influence</h2>
                      <table>
                        <thead><tr><th>#</th><th>Account</th><th style={{ textAlign: "right" }}>Risk</th><th style={{ textAlign: "right" }}>Influence</th><th>Why flagged</th></tr></thead>
                        <tbody>
                          {report.accounts.map((a) => (
                            <tr key={a.account_id}>
                              <td>{a.influence_rank}</td>
                              <td><Link className="lnk" href={`/accounts/${encodeURIComponent(a.account_id)}`}>{a.account_id}</Link></td>
                              <td style={{ textAlign: "right" }}><b style={{ color: a.risk !== null ? riskColor(a.risk) : undefined }}>{a.risk !== null ? Math.round(a.risk) : "—"}</b></td>
                              <td style={{ textAlign: "right" }}>{a.attention_influence.toFixed(1)}</td>
                              <td className="mute small">{a.factors.join("; ") || "no single dominant factor"}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                      <h2 style={{ marginTop: 16 }}>Strongest attention-linked pairs</h2>
                      {report.top_attention_pairs.length ? (
                        <table>
                          <thead><tr><th>From</th><th>To</th><th style={{ textAlign: "right" }}>Attention</th><th>Observed transfers</th></tr></thead>
                          <tbody>
                            {report.top_attention_pairs.map((p, i) => (
                              <tr key={i}>
                                <td>{p.from_account}</td><td>{p.to_account}</td>
                                <td style={{ textAlign: "right" }}>{(p.attention * 100).toFixed(1)}%</td>
                                <td className="mute small">{p.observed_transfer ? `${p.observed_transfer.count} transfers · ${inr(p.observed_transfer.amount)}` : "none observed"}</td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      ) : <p className="mute">No account pairs.</p>}
                    </section>

                    {(report.evidence.chains.length > 0 || report.evidence.cycles.length > 0) && (
                      <section className="card">
                        <h2>Evidence chains &amp; cycles</h2>
                        {report.evidence.chains.length > 0 && (
                          <>
                            <p className="lbl">Forwarding chains (observed sequences)</p>
                            <ul>{report.evidence.chains.slice(0, 8).map((ch, i) => (
                              <li key={i}>{ch.hops} transfers · {ch.accounts.join(", ")} · <code>{ch.transaction_ids.join(", ")}</code></li>
                            ))}</ul>
                          </>
                        )}
                        {report.evidence.cycles.length > 0 && (
                          <>
                            <p className="lbl">Cycles</p>
                            <ul>{report.evidence.cycles.slice(0, 8).map((ch, i) => (
                              <li key={i}>{ch.hops} transfers · {ch.accounts.join(", ")} · <code>{ch.transaction_ids.join(", ")}</code></li>
                            ))}</ul>
                          </>
                        )}
                        <p className="mute small">Observed transfer sequences, not fund attribution. Cross-check these transaction IDs in Networks before verifying.</p>
                      </section>
                    )}

                    {complaint.status === "draft" && (
                      <section className="card">
                        <h2>Cross-verify before filing</h2>
                        <p className="mute small" style={{ marginTop: 0 }}>Tick every check yourself against Networks, the account pages and bank KYC. The report cannot be verified until all are ticked.</p>
                        {checklist.map((c) => (
                          <label key={c.key} className="factorrow" style={{ display: "flex", gap: 8, alignItems: "flex-start" }}>
                            <input type="checkbox" checked={!!checks[c.key]} style={{ marginTop: 3 }}
                              onChange={(e) => setChecks((v) => ({ ...v, [c.key]: e.target.checked }))} />
                            <span>{c.label}</span>
                          </label>
                        ))}
                        <p className="lbl" style={{ marginTop: 12 }}>Verification notes</p>
                        <textarea value={notes} onChange={(e) => setNotes(e.target.value)} placeholder="What did you check? What remains unclear? Why does a legitimate explanation not fit?" />
                        <div className="row" style={{ marginTop: 10 }}>
                          <button className="btn-primary" disabled={busy || !allChecked} onClick={() => doVerify("verified")}>Verify report</button>
                          <button disabled={busy} onClick={() => doVerify("rejected")}>Reject report</button>
                        </div>
                      </section>
                    )}

                    {complaint.status === "verified" && (
                      <section className="card">
                        <h2>File to Cyber Crime</h2>
                        <p className="mute small" style={{ marginTop: 0 }}>
                          Verified by {complaint.verified_by} at {(complaint.verified_at ?? "").replace("T", " ").slice(0, 19)}.
                          Filing records the complaint in TRACE and marks the network&apos;s accounts complaint_filed.
                          Submit the downloaded complaint pack on the Cyber Crime portal / bank nodal cell for action on the holder or scammer.
                        </p>
                        <label className="small">Portal reference (optional — generated if blank)
                          <input value={extRef} onChange={(e) => setExtRef(e.target.value)} placeholder="CC-2026-XXXXXXXX" />
                        </label>
                        <div className="row" style={{ marginTop: 10 }}>
                          <button className="btn-primary" disabled={busy} onClick={doFile}>File complaint</button>
                          <button disabled={busy} onClick={downloadPack}>Download complaint pack (.md)</button>
                        </div>
                      </section>
                    )}

                    <section className="card">
                      <h2>Caveats</h2>
                      <ul className="mute small">{report.caveats.map((c) => <li key={c}>{c}</li>)}</ul>
                    </section>
                  </>
                )}
              </>
            )}
          </div>
        </div>
      )}
    </main>
  );
}
