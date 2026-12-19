import { API } from "./api";

export type Quote = { mode: string; rows: number; band: string; band_max_rows: number; price_inr: number; price: string; indicative: boolean };
export type Publish = { status: "none" | "publishing" | "ready" | "failed"; dataset_id?: string; analysis_id?: string; detail?: string };
export type JobSummary = {
  job_id: string; created_at: string; rows: number; tokenised: Record<string, number>; dropped_columns: string[];
  quote: Quote; stages: { masked: boolean; analysed: boolean; unmasked: boolean }; vault_present: boolean;
  publish: Publish;
  summary: { networks_flagged: number; accounts_in_flagged_networks: number; highest_network_risk: number | null } | null;
};
export type MaskResult = JobSummary & {
  masking: { rows_in: number; rows_out: number; free_text_sanitised: Record<string, number>; leak_check: { passed: boolean; columns_checked: string[]; one_to_one: boolean } };
  preview: { raw: Record<string, string>[]; masked: Record<string, string>[] };
};
export type Config = {
  bank_demo_enabled: boolean; database: boolean; threshold_tx_per_month: number; max_rows_per_report: number;
  sample_sizes: Record<string, number>;
};
export type PlanInfo = {
  monthly_transactions: number; recommended_mode: "api" | "masked_report"; available_today: boolean; note?: string;
  per_report?: Quote; annual_plan?: { price: string; list_price_inr: number; discount: number; reports: number; band: string };
  onboarding_fee?: string;
  indicative_price?: { platform_fee_per_year: string; included_seats: number; extra_seat_per_year: string };
};
export type Member = { account_id: string; risk: number | null; network_id: string | null; factors: string[] };
export type ReportNet = {
  network_id: string; risk: number | null; size: number; mean_risk: number | null; coordination: number | null;
  internal_volume: number | null; members: Member[]; members_truncated: boolean;
};
export type Report = {
  job_id: string; generated_at: string; caveat: string;
  dataset: { transactions: number; accounts: number; first_timestamp: string; last_timestamp: string; total_amount: number | null };
  summary: { networks_flagged: number; accounts_in_flagged_networks: number; highest_network_risk: number | null };
  networks: ReportNet[]; top_accounts: Member[];
};
export type Unmasked = { job_id: string; stats: { tokens_replaced: number; unknown_tokens: number }; report: Report; markdown: string };

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const r = await fetch(`${API}/api/masking${path}`, { cache: "no-store", ...init });
  if (!r.ok) {
    let m = r.statusText;
    try { m = (await r.json()).detail ?? m; } catch {}
    throw new Error(m);
  }
  return r.json() as Promise<T>;
}
const json = (body: unknown): RequestInit => ({ method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });

export const masking = {
  config: () => call<Config>("/config"),
  plan: (monthlyTx: number) => call<{ plan: PlanInfo }>(`/plans?monthly_tx=${monthlyTx}`).then((r) => r.plan),
  jobs: () => call<JobSummary[]>("/jobs"),
  job: (id: string) => call<JobSummary>(`/jobs/${id}`),
  remove: (id: string) => call<{ deleted: string }>(`/jobs/${id}`, { method: "DELETE" }),
  maskFile: (file: File, passphrase: string, monthlyTx?: number) => {
    const fd = new FormData();
    fd.append("file", file); fd.append("passphrase", passphrase);
    if (monthlyTx) fd.append("monthly_tx", String(monthlyTx));
    return call<MaskResult>("/bank/mask", { method: "POST", body: fd });
  },
  maskSample: (passphrase: string, size: "small" | "standard", monthlyTx?: number) =>
    call<MaskResult>("/bank/sample", json({ passphrase, size, monthly_tx: monthlyTx ?? null })),
  analyse: (id: string) => call<JobSummary>(`/trace/analyse/${id}`, { method: "POST" }),
  report: (id: string) => call<Report>(`/trace/report/${id}`),
  reportUrl: (id: string, format: "json" | "md") => `${API}/api/masking/trace/report/${id}?format=${format}`,
  unmask: (id: string, passphrase: string) => call<Unmasked>(`/bank/unmask/${id}`, json({ passphrase })),
};
