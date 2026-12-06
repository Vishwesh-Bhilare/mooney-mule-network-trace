"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useAnalysis } from "./AnalysisContext";
import type { AnalysisRow } from "@/lib/api";

const NAV = [
  { href: "/", label: "Overview" },
  { href: "/explorer", label: "Network Explorer" },
];
const label = (a: AnalysisRow) =>
  `${a.analysis_id} · ${a.filename ?? "dataset"} · ${a.networks} networks · ${(a.created_at ?? "").slice(0, 16).replace("T", " ")}`;

export default function Header() {
  const path = usePathname();
  const { analyses, current, select, loading, error } = useAnalysis();
  return (
    <header className="hdr">
      <span className="brand">TRACE</span>
      <nav>
        {NAV.map((n) => (
          <Link key={n.href} href={n.href} className={path === n.href ? "on" : ""}>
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
    </header>
  );
}
