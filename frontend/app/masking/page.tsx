"use client";
import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { useRouter } from "next/navigation";
import { useAnalysis } from "@/components/AnalysisContext";
import { msg } from "@/lib/api";
import { masking, type Config, type JobSummary, type MaskResult, type PlanInfo, type Report, type Unmasked } from "@/lib/masking";

const DEMO_PASS = "demo-passphrase-123";
const norm = (c: string) => c.trim().toLowerCase().replace(/\s+/g, "_");

function save(name: string, text: string, type: string) {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([text], { type }));
  a.download = name;
  a.click();
  URL.revokeObjectURL(a.href);
}

function Stage({ n, title, side, children }: { n: number; title: string; side: "Bank" | "TRACE"; children: ReactNode }) {
  return (
    <section className="card" style={{ marginTop: 16, borderLeft: `4px solid ${side === "Bank" ? "#0f766e" : "#b45309"}` }}>
      <div className="row" style={{ justifyContent: "space-between" }}>
        <h2 style={{ margin: 0, fontSize: 17 }}>{n} · {title}</h2>
        <span className={side === "Bank" ? "badge on" : "badge"}>{side} side</span>
      </div>
      {children}
    </section>
  );
}

function Preview({ rows, title, dropped }: { rows: Record<string, string>[]; title: string; dropped?: string[] }) {
  if (!rows.length) return null;
  const cols = Object.keys(rows[0]);
  return (
    <div style={{ marginTop: 10 }}>
      <div className="lbl">{title}</div>
      <div style={{ overflowX: "auto" }}>
        <table className="small">
          <thead><tr>{cols.map((c) => <th key={c} className={dropped?.includes(norm(c)) ? "red" : undefined}>{c}{dropped?.includes(norm(c)) ? " (dropped)" : ""}</th>)}</tr></thead>
          <tbody>{rows.map((r, i) => <tr key={i}>{cols.map((c) => <td key={c} className={dropped?.includes(norm(c)) ? "red" : undefined} style={{ whiteSpace: "nowrap" }}>{String(r[c]).slice(0, 26)}</td>)}</tr>)}</tbody>
        </table>
      </div>
    </div>
  );
}

function NetTable({ report, limit = 6 }: { report: Report; limit?: number }) {
  return (
    <div style={{ overflowX: "auto" }}>
      <table className="small">
        <thead><tr><th>Network</th><th>Risk</th><th>Accounts</th><th>Highest-risk accounts</th><th>Why the top one is flagged</th></tr></thead>
        <tbody>
          {report.networks.slice(0, limit).map((n) => (
            <tr key={n.network_id}>
              <td><b>{n.network_id}</b></td>
              <td>{n.risk}</td>
              <td>{n.size}</td>
              <td><code>{n.members.slice(0, 3).map((m) => m.account_id).join(", ")}</code></td>
              <td>{n.members[0]?.factors.slice(0, 2).join("; ") || "-"}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export default function MaskingPage() {
  const router = useRouter();
  const { select, reload } = useAnalysis();
  const fileRef = useRef<HTMLInputElement>(null);
  const [cfg, setCfg] = useState<Config | null>(null);
  const [jobs, setJobs] = useState<JobSummary[]>([]);
  const [jobId, setJobId] = useState<string | null>(null);
  const [job, setJob] = useState<JobSummary | null>(null);
  const [maskRes, setMaskRes] = useState<MaskResult | null>(null);
  const [report, setReport] = useState<Report | null>(null);
  const [unmasked, setUnmasked] = useState<Unmasked | null>(null);
  const [pass, setPass] = useState(DEMO_PASS);
  const [pass2, setPass2] = useState(DEMO_PASS);
  const [size, setSize] = useState<"small" | "standard">("small");
  const [file, setFile] = useState<File | null>(null);
  const [vol, setVol] = useState(120000);
  const [plan, setPlan] = useState<PlanInfo | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);

  const refreshJobs = useCallback(() => masking.jobs().then(setJobs).catch(() => {}), []);
  useEffect(() => {
    masking.config().then(setCfg).catch((e) => setErr(msg(e)));
    refreshJobs();
  }, [refreshJobs]);
  useEffect(() => {
    const t = setTimeout(() => masking.plan(vol).then(setPlan).catch(() => setPlan(null)), 250);
    return () => clearTimeout(t);
  }, [vol]);

  const open = useCallback(async (id: string) => {
    setJobId(id); setUnmasked(null); setReport(null); setErr(null);
    try {
      const j = await masking.job(id);
      setJob(j);
      if (j.stages.analysed) setReport(await masking.report(id));
    } catch (e) { setErr(msg(e)); }
  }, []);

  // while TRACE saves the analysis for its other screens, poll until it is ready
  useEffect(() => {
    if (!jobId || job?.publish.status !== "publishing") return;
    const t = setInterval(() => masking.job(jobId).then(setJob).catch(() => {}), 2500);
    return () => clearInterval(t);
  }, [jobId, job?.publish.status]);

  const run = async (what: string, fn: () => Promise<void>) => {
    setBusy(what); setErr(null);
    try { await fn(); } catch (e) { setErr(msg(e)); } finally { setBusy(null); }
  };

  const afterMask = async (r: MaskResult) => {
    setMaskRes(r); setJobId(r.job_id); setJob(r); setReport(null); setUnmasked(null); setPass2(pass);
    refreshJobs();
  };
  const doMask = (sample: boolean) => run("mask", async () => {
    if (!sample && !file) throw new Error("choose a CSV file first");
    await afterMask(sample ? await masking.maskSample(pass, size, vol) : await masking.maskFile(file!, pass, vol));
  });
  const doAnalyse = () => run("analyse", async () => {
    if (!jobId) return;
    setJob(await masking.analyse(jobId));
    setReport(await masking.report(jobId));
    refreshJobs();
  });
  const doUnmask = () => run("unmask", async () => {
    if (!jobId) return;
    setUnmasked(await masking.unmask(jobId, pass2));
    setJob(await masking.job(jobId));
    refreshJobs();
  });
  const doRemove = (id: string) => run("remove", async () => {
    await masking.remove(id);
    if (id === jobId) { setJobId(null); setJob(null); setReport(null); setUnmasked(null); setMaskRes(null); }
    refreshJobs();
  });
  const openInTrace = () => {
    const aid = job?.publish.analysis_id;
    if (!aid) return;
    select(aid); reload(); router.push("/");
  };

  const preview = maskRes && maskRes.job_id === jobId ? maskRes : null;
  const pub = job?.publish;

  return (
    <main className="page">
      <h1>Masking line</h1>
      <p className="mute" style={{ maxWidth: 780 }}>
        The bank masks its own data first: account numbers and transaction IDs become random tokens and the mapping stays in an
        encrypted vault at the bank. TRACE analyses only the tokens and returns a masked report, which only the bank can turn back
        into real account numbers.
      </p>
      <div className="banner">
        <b>Demo mode.</b> Both sides run on this machine so the whole flow can be shown. At a real bank, step 1 and step 3 are the
        command-line tool <code>python -m masking_line</code> running inside the bank, and TRACE never touches the vault.
      </div>
      {err && <p className="err">{err}</p>}

      <section className="card" style={{ marginTop: 16 }}>
        <h2>Which mode is a bank in?</h2>
        <div className="row">
          <label className="small mute">Transactions per month{" "}
            <input type="number" min={0} step={10000} value={vol} onChange={(e) => setVol(Math.max(0, Number(e.target.value) || 0))} style={{ width: 130 }} />
          </label>
          {plan && (plan.recommended_mode === "masked_report" ? (
            <span><span className="badge on">Masked report</span>{" "}
              {plan.per_report && <>one report: <b>{plan.per_report.price}</b> (band {plan.per_report.band}); annual plan <b>{plan.annual_plan?.price}</b>, onboarding {plan.onboarding_fee} waived</>}
            </span>
          ) : (
            <span><span className="badge">API access</span>{" "}
              <span className="mute small">{plan.note} Indicative: {plan.indicative_price?.platform_fee_per_year} per year including {plan.indicative_price?.included_seats} seats.</span></span>
          ))}
        </div>
        {cfg && <p className="small mute" style={{ margin: "8px 0 0" }}>
          Rule: strictly more than {cfg.threshold_tx_per_month.toLocaleString("en-IN")} transactions a month gets API access; otherwise masked reports
          (one report job handles up to {cfg.max_rows_per_report.toLocaleString("en-IN")} transactions). Prices are indicative.
        </p>}
      </section>

      {cfg && !cfg.bank_demo_enabled ? (
        <section className="card" style={{ marginTop: 16 }}>
          <h2>Bank-side demo is switched off on this server</h2>
          <p className="small mute" style={{ marginBottom: 0 }}>
            This is the production setting: masking happens at the bank with <code>python -m masking_line mask</code>, and only
            <code> masked_transactions.csv</code> is uploaded to TRACE on the home page.
          </p>
        </section>
      ) : (
        <>
          <Stage n={1} title="Mask the bank's data" side="Bank">
            <div className="row" style={{ marginTop: 10 }}>
              <label className="small mute">Vault passphrase (12+ characters)<br />
                <input type="password" value={pass} onChange={(e) => setPass(e.target.value)} style={{ width: 220 }} autoComplete="off" />
              </label>
              <label className="small mute">Sample size<br />
                <select value={size} onChange={(e) => setSize(e.target.value as "small" | "standard")}>
                  <option value="small">Small (about 15,000 transactions)</option>
                  <option value="standard">Standard (about 40,000)</option>
                </select>
              </label>
              <div style={{ alignSelf: "end" }}>
                <button className="btn-primary" disabled={!!busy} onClick={() => doMask(true)}>
                  {busy === "mask" ? "Masking…" : "Use a sample bank export"}
                </button>
              </div>
            </div>
            <div className="row" style={{ marginTop: 10 }}>
              <input ref={fileRef} type="file" accept=".csv" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
              <button disabled={!!busy || !file} onClick={() => doMask(false)}>Mask this file</button>
              <span className="small mute">Needs columns: transaction_id, source_account, destination_account, amount, timestamp. Sample data is synthetic.</span>
            </div>
            {preview && (
              <>
                <div className="row" style={{ marginTop: 14 }}>
                  <span className="badge on">Leak check {preview.masking.leak_check.passed ? "passed" : "FAILED"}</span>
                  <span className="small">{preview.masking.rows_out.toLocaleString("en-IN")} rows</span>
                  <span className="small">{(preview.tokenised.ACC ?? 0).toLocaleString("en-IN")} accounts and {(preview.tokenised.TXN ?? 0).toLocaleString("en-IN")} transaction IDs tokenised</span>
                  <span className="small">Dropped columns: {preview.dropped_columns.join(", ") || "none"}</span>
                  <span className="small">Quote: <b>{preview.quote.price}</b> (band {preview.quote.band})</span>
                </div>
                <Preview rows={preview.preview.raw} title="Before: what the bank has (first rows)" dropped={preview.dropped_columns} />
                <Preview rows={preview.preview.masked} title="After: the only thing that leaves the bank" />
              </>
            )}
          </Stage>

          <Stage n={2} title="TRACE analyses the masked file" side="TRACE">
            <p className="small mute" style={{ margin: "8px 0" }}>
              TRACE receives only <code>masked_transactions.csv</code> and its manifest. It refuses any file that is not tokenised, and this
              step never reads the vault.
            </p>
            <div className="row">
              <button className="btn-primary" disabled={!!busy || !job || job.stages.analysed} onClick={doAnalyse}>
                {busy === "analyse" ? "Analysing…" : job?.stages.analysed ? "Analysed" : "Send masked file to TRACE and analyse"}
              </button>
              {report && <>
                <a className="lnk small" href={masking.reportUrl(report.job_id, "md")} target="_blank" rel="noreferrer">Masked report (md)</a>
                <a className="lnk small" href={masking.reportUrl(report.job_id, "json")} target="_blank" rel="noreferrer">(json)</a>
              </>}
            </div>
            {report && (
              <>
                <p style={{ margin: "12px 0 4px" }}>
                  <b>{report.summary.networks_flagged}</b> networks flagged, <b>{report.summary.accounts_in_flagged_networks}</b> accounts, highest network risk <b>{report.summary.highest_network_risk}</b>.
                  Every identifier below is a token.
                </p>
                <NetTable report={report} />
                <div className="row" style={{ marginTop: 12 }}>
                  {pub?.status === "publishing" && <span className="badge">Saving for the other TRACE screens… (large files can take a minute or two)</span>}
                  {pub?.status === "ready" && <><span className="badge on">Ready in the review queue</span>
                    <button className="btn-primary" onClick={openInTrace}>Open in the review queue</button></>}
                  {pub?.status === "failed" && <span className="small err">{pub.detail}</span>}
                </div>
              </>
            )}
          </Stage>

          <Stage n={3} title="The bank un-masks the report" side="Bank">
            <div className="row" style={{ marginTop: 10 }}>
              <label className="small mute">Vault passphrase<br />
                <input type="password" value={pass2} onChange={(e) => setPass2(e.target.value)} style={{ width: 220 }} autoComplete="off" />
              </label>
              <div style={{ alignSelf: "end" }}>
                <button className="btn-primary" disabled={!!busy || !job?.stages.analysed || !job.vault_present} onClick={doUnmask}>
                  {busy === "unmask" ? "Un-masking…" : "Un-mask with the vault"}
                </button>
              </div>
              {!job?.stages.analysed && <span className="small mute">Available once TRACE has produced a report.</span>}
            </div>
            {unmasked && (
              <>
                <p style={{ margin: "12px 0 4px" }}>
                  <b>{unmasked.stats.tokens_replaced.toLocaleString("en-IN")}</b> tokens replaced with real account numbers and transaction IDs. This is what only the bank can read:
                </p>
                <NetTable report={unmasked.report} />
                <div className="row" style={{ marginTop: 10 }}>
                  <button onClick={() => save(`trace_report_${unmasked.job_id}.md`, unmasked.markdown, "text/markdown")}>Download report (md)</button>
                  <button onClick={() => save(`trace_report_${unmasked.job_id}.json`, JSON.stringify(unmasked.report, null, 1), "application/json")}>Download (json)</button>
                  <span className="small mute">Not stored on the server; it exists only in this page.</span>
                </div>
              </>
            )}
          </Stage>
        </>
      )}

      {jobs.length > 0 && (
        <section className="card" style={{ marginTop: 16 }}>
          <h2>Jobs on this server</h2>
          <table className="small">
            <thead><tr><th>Job</th><th>Created</th><th>Rows</th><th>Masked</th><th>Analysed</th><th>Un-masked</th><th /></tr></thead>
            <tbody>
              {jobs.map((j) => (
                <tr key={j.job_id}>
                  <td><button className="lnk" style={{ border: 0, background: "none", padding: 0 }} onClick={() => open(j.job_id)}>{j.job_id}</button></td>
                  <td>{j.created_at.slice(0, 16).replace("T", " ")}</td>
                  <td>{j.rows.toLocaleString("en-IN")}</td>
                  <td>{j.stages.masked ? "✓" : "-"}</td><td>{j.stages.analysed ? "✓" : "-"}</td><td>{j.stages.unmasked ? "✓" : "-"}</td>
                  <td>{cfg?.bank_demo_enabled && <button disabled={!!busy} onClick={() => doRemove(j.job_id)}>Delete</button>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      )}

      <p className="small mute" style={{ marginTop: 16 }}>
        Masking pseudonymises data; it does not anonymise it. Amounts, times and the transfer-graph shape are kept because detection needs them.
        Scores rank accounts for review; they are not findings of wrongdoing.
      </p>
    </main>
  );
}
