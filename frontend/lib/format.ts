/** Indian-format display helpers shared by the redesigned pages. */
import { inr } from "./risk";

export { inr };

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/** ₹16.02 crore / ₹6.2 lakh / ₹999 — compact Indian units. */
export function inrShort(v: number): string {
  const trim = (s: string) => s.replace(/\.0+$|(\.\d*?)0+$/, "$1");
  if (Math.abs(v) >= 1e7) return `₹${trim((v / 1e7).toFixed(2))} crore`;
  if (Math.abs(v) >= 1e5) return `₹${trim((v / 1e5).toFixed(1))} lakh`;
  return inr(v);
}

/** "5 Jan" (UTC, so server timestamps don't shift a day). */
export function fmtDay(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = new Date(iso);
  return `${d.getUTCDate()} ${MONTHS[d.getUTCMonth()]}`;
}

/** "5 Jan, 22:20" */
export function fmtDayTime(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = new Date(iso);
  const hh = String(d.getUTCHours()).padStart(2, "0");
  const mm = String(d.getUTCMinutes()).padStart(2, "0");
  return `${fmtDay(iso)}, ${hh}:${mm}`;
}

/** "22:20" */
export function fmtTime(iso: string | null | undefined): string {
  if (!iso) return "";
  const d = new Date(iso);
  return `${String(d.getUTCHours()).padStart(2, "0")}:${String(d.getUTCMinutes()).padStart(2, "0")}`;
}

/** "1 and 31 January" when the range sits inside one month, else "5 Jan and 10 Feb". */
export function fmtDateRange(first: string | null, last: string | null): string {
  if (!first || !last) return "";
  const a = new Date(first), b = new Date(last);
  if (a.getUTCFullYear() === b.getUTCFullYear() && a.getUTCMonth() === b.getUTCMonth()) {
    return `${a.getUTCDate()} and ${b.getUTCDate()} ${MONTHS[a.getUTCMonth()]}`;
  }
  return `${fmtDay(first)} and ${fmtDay(last)}`;
}

/** Milliseconds per day, for sparkline positioning. */
export const DAY_MS = 86400000;
