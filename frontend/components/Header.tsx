"use client";
import { useState, type FormEvent } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useAnalysis } from "./AnalysisContext";
import { useAdmin } from "./AdminContext";
import type { AnalysisRow } from "@/lib/api";

const NAV = [
  { href: "/", label: "Overview" },
  { href: "/explorer", label: "Network Explorer" },
  { href: "/accounts", label: "Account Intelligence" },
  { href: "/investigations", label: "Investigation Workspace" },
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
      <span className="adminbox">
        <span className="badge on">Admin · {admin}</span>
        <button onClick={logout}>Log out</button>
      </span>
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
      <button onClick={() => { setOpen(true); setErr(null); }}>Admin login</button>
      {open && (
        <div className="modal-wrap" onClick={() => setOpen(false)}>
          <form className="modal card" onClick={(e) => e.stopPropagation()} onSubmit={submit}>
            <h1>Admin login</h1>
            <p className="mute small">
              Log in to use TRACE-internal controls (hold / report an account or transaction for
              review). These are recorded flags in TRACE only — they do not stop or freeze any
              real bank transfer. Browsing, accounts and investigations need no login.
            </p>
            <label>Username<input value={user} onChange={(e) => setUser(e.target.value)} autoComplete="username" required /></label>
            <label>Password<input type="password" value={pass} onChange={(e) => setPass(e.target.value)} autoComplete="current-password" required /></label>
            {err && <p className="err small">{err}</p>}
            <div className="row">
              <button className="btn" type="submit" disabled={busy}>{busy ? "Logging in…" : "Log in"}</button>
              <button type="button" onClick={() => setOpen(false)}>Cancel</button>
            </div>
            <p className="mute small">Local dev default (unless configured on the server): admin / admin123</p>
          </form>
        </div>
      )}
    </>
  );
}

export default function Header() {
  const path = usePathname();
  const { analyses, current, select, loading, error } = useAnalysis();
  const navOn = (href: string) => path === href || (href !== "/" && path.startsWith(href));
  return (
    <header className="hdr">
      <Link href="/" className="brand">TRACE</Link>
      <nav>
        {NAV.map((n) => (
          <Link key={n.href} href={n.href} className={navOn(n.href) ? "on" : ""}>
            {n.label}
          </Link>
        ))}
      </nav>
      <div className="grow" />
      {error ? <span className="err">API unreachable</span> : null}
      <select value={current?.analysis_id ?? ""} onChange={(e) => select(e.target.value)} disabled={loading || !analyses.length}>
        {!analyses.length && <option value="">{loading ? "loading…" : "no analyses"}</option>}
        {analyses.map((a) => (
          <option key={a.analysis_id} value={a.analysis_id}>
            {label(a)}
          </option>
        ))}
      </select>
      <AdminButton />
    </header>
  );
}
