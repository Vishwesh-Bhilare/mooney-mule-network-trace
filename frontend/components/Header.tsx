"use client";
import { useState, type FormEvent } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useAnalysis } from "./AnalysisContext";
import { useAdmin } from "./AdminContext";
import type { AnalysisRow } from "@/lib/api";

const NAV = [
  { href: "/", label: "Review queue" },
  { href: "/explorer", label: "Networks" },
  { href: "/tracker", label: "Route tracker" },
  { href: "/accounts", label: "Accounts" },
  { href: "/investigations", label: "Cases" },
  { href: "/admin", label: "Admin queue" },
  { href: "/simulate", label: "Simulator" },
  { href: "/masking", label: "Masking line" },
  { href: "/business", label: "Business model" },
];
const label = (a: AnalysisRow) =>
  `${a.analysis_id} · ${a.filename ?? "dataset"} · ${a.networks} networks · ${(a.created_at ?? "").slice(0, 16).replace("T", " ")}`;

function AdminButton() {
  const { admin, login, logout } = useAdmin();
  const [open, setOpen] = useState(false);
  const [user, setUser] = useState("");
  const [pass, setPass] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  if (admin) {
    return (
      <div className="adminbox">
        <span className="badge on" style={{ textAlign: "center" }}>Admin · {admin}</span>
        <button onClick={logout}>Log out</button>
      </div>
    );
  }

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true); setErr(null);
    try {
      await login(user.trim(), pass);
      setOpen(false); setPass("");
    } catch (ex) {
      setErr(ex instanceof Error ? ex.message : String(ex));
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <button className="adminbtn" onClick={() => { setOpen(true); setErr(null); }}>Admin login</button>
      {open && (
        <div className="modal-wrap" onClick={() => setOpen(false)}>
          <form className="modal card" onClick={(e) => e.stopPropagation()} onSubmit={submit}>
            <h1>Admin login</h1>
            <p className="mute small">
              Log in as a bank admin employee to work the flagged-network queue: hold (stop in
              TRACE) a suspected mule network, generate the self-attention complaint report,
              cross-verify it and file it to Cyber Crime. These are recorded flags in TRACE only —
              real-world action on an account holder or scammer is taken by the bank / cyber cell
              on the filed complaint. Browsing, accounts and cases need no login.
            </p>
            <label>Username<input value={user} onChange={(e) => setUser(e.target.value)} autoComplete="username" required /></label>
            <label>Password<input type="password" value={pass} onChange={(e) => setPass(e.target.value)} autoComplete="current-password" required /></label>
            {err && <p className="err small">{err}</p>}
            <div className="row">
              <button className="btn-primary" type="submit" disabled={busy}>{busy ? "Logging in…" : "Log in"}</button>
              <button type="button" onClick={() => setOpen(false)}>Cancel</button>
            </div>
            <p className="mute small">No default admin password — it is configured on the server via ADMIN_PASSWORD (unset = admin login disabled).</p>
          </form>
        </div>
      )}
    </>
  );
}

export default function Sidebar() {
  const path = usePathname();
  const { admin } = useAdmin();
  const { analyses, current, select, loading, error, reload } = useAnalysis();
  // The admin queue is only shown to logged-in admins.
  const nav = NAV.filter((n) => n.href !== "/admin" || admin);
  const navOn = (href: string) => (href === "/" ? path === "/" : path.startsWith(href));
  return (
    <aside className="navside">
      <Link href="/" className="brandmark" title="TRACE — review queue">
        <svg width="26" height="26" viewBox="0 0 28 28" aria-hidden="true">
          <polyline points="3,17 10,7 16,13 24.5,5.5" fill="none" stroke="#0f766e" strokeWidth="2.6" strokeLinecap="round" strokeLinejoin="round" />
          <circle cx="24.5" cy="5.5" r="3" fill="#b02a2e" />
        </svg>
        <span className="t">TRACE</span>
      </Link>
      <nav>
        {nav.map((n) => (
          <Link key={n.href} href={n.href} className={`navlink${navOn(n.href) ? " on" : ""}`}>
            <span className="t">{n.label}</span>
          </Link>
        ))}
      </nav>
      <div className="grow" />
      {error ? (
        <button className="err small" style={{ border: 0, background: "none", padding: "6px 2px", textAlign: "left" }}
          onClick={reload} title={`${error} — click to retry`}>
          API unreachable — retry
        </button>
      ) : null}
      <div className="analysisbox">
        <label>
          <span>Analysis</span>
          <select value={current?.analysis_id ?? ""} onChange={(e) => select(e.target.value)} disabled={loading || !analyses.length} title={current ? label(current) : undefined}>
            {!analyses.length && <option value="">{loading ? "loading…" : "no analyses"}</option>}
            {analyses.map((a) => (
              <option key={a.analysis_id} value={a.analysis_id}>
                {label(a)}
              </option>
            ))}
          </select>
        </label>
      </div>
      <AdminButton />
      <p className="sidefoot">Scores rank accounts for review; they do not show wrongdoing.</p>
    </aside>
  );
}
