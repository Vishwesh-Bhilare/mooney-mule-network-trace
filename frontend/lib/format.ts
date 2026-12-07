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

/**
 * Wall-clock parts of an ISO timestamp.
 * Timezone-aware values (PostgreSQL, "+00:00"/"Z") are read in UTC, matching
 * how they were stored. Naive values (network-detail transfers, whose
 * timestamps come from the normalised DataFrame) are read as written —
 * parsing them as browser-local time and then converting to UTC would
 * shift the displayed time by the viewer's UTC offset.
 */
function parts(iso: string): { day: number; mon: number; hh: string; mm: string } {
  const naive = iso.match(/^(\d{4})-(\d{2})-(\d{2})(?:[T ](\d{2}):(\d{2}))?/);
  const hasTz = /(?:[Zz]|[+-]\d{2}:?\d{2})$/.test(iso.trim());
  if (naive && !hasTz) {
    return {
      day: Number(naive[3]),
      mon: Number(naive[2]) - 1,
      hh: naive[4] ?? "00",
      mm: naive[5] ?? "00",
    };
  }
  const d = new Date(iso);
  return {
    day: d.getUTCDate(),
    mon: d.getUTCMonth(),
    hh: String(d.getUTCHours()).padStart(2, "0"),
    mm: String(d.getUTCMinutes()).padStart(2, "0"),
  };
}

/** "5 Jan" */
export function fmtDay(iso: string | null | undefined): string {
  if (!iso) return "—";
  const p = parts(iso);
  return `${p.day} ${MONTHS[p.mon]}`;
}

/** "5 Jan, 22:20" */
export function fmtDayTime(iso: string | null | undefined): string {
  if (!iso) return "—";
  const p = parts(iso);
  return `${fmtDay(iso)}, ${p.hh}:${p.mm}`;
}

/** "22:20" */
export function fmtTime(iso: string | null | undefined): string {
  if (!iso) return "";
  const p = parts(iso);
  return `${p.hh}:${p.mm}`;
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
