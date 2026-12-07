export const API = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export const msg = (e: unknown) => (e instanceof Error ? e.message : String(e));

async function parse<T>(r: Response): Promise<T> {
  if (!r.ok) {
    let m = r.statusText;
    try {
      m = (await r.json()).detail ?? m;
    } catch {}
    throw new Error(`${r.status}: ${m}`);
  }
  return r.json() as Promise<T>;
}
const get = <T,>(p: string) => fetch(`${API}${p}`, { cache: "no-store" }).then((r) => parse<T>(r));
const post = <T,>(p: string, body: unknown) =>
  fetch(`${API}${p}`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }).then((r) => parse<T>(r));
const patch = <T,>(p: string, body: unknown) =>
  fetch(`${API}${p}`, { method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }).then((r) => parse<T>(r));
const authPost = <T,>(p: string, body: unknown, token: string) =>
  fetch(`${API}${p}`, { method: "POST", headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` }, body: JSON.stringify(body) }).then((r) => parse<T>(r));
const getAuth = <T,>(p: string, token: string) =>
  fetch(`${API}${p}`, { headers: { Authorization: `Bearer ${token}` } }).then((r) => parse<T>(r));

export type AnalysisRow = {
  analysis_id: string; dataset_id: string; filename: string | null; status: string;
  networks: number; created_at: string | null; finished_at: string | null;
};
export type Overview = {
  analysis_id: string; dataset_id: string; status: string;
  transactions: number; total_volume: number; first_tx: string | null; last_tx: string | null;
  accounts: number; networks: number; accounts_in_networks: number;
  high_priority_accounts: number; review_accounts: number;
  thresholds: { high_priority: number; review: number };
  risk_histogram: { range: string; accounts: number }[];
  top_networks: { network_id: string; size: number; risk: number; coordination: number | null; internal_volume: number | null; internal_transfers: number; active_days: { date: string; count: number }[] }[];
  top_accounts: { account_id: string; risk: number }[];
  daily_activity: { date: string; transactions: number; volume: number }[];
  note: string;
};
export type NetworkSummary = {
  network_id: string; size: number; risk: number; mean_risk: number; p90_risk: number;
  coordination: number; internal_volume: number; member_count: number;
};
export type AccountCard = {
  account_id: string; risk: number; network_id?: string | null;
  weights?: Record<"Sg" | "Sb" | "St" | "Sf", number>;
  components: Record<"Sg" | "Sb" | "St" | "Sf", { score: number; weighted: number }>;
  factors: string[]; chain_evidence_tx_ids: string[]; cycle_evidence_tx_ids: string[]; community: number | null;
};
export type NetworkDetail = Omit<NetworkSummary, "member_count"> & {
  accounts: AccountCard[];
  edges: { source: string; target: string; count: number; amount: number; transaction_ids: string[] }[];
  transfers: { transaction_id: string; source: string; destination: string; amount: number; timestamp: string }[];
  transfers_truncated: boolean;
  caveat: string;
};
export type Neighbor = { account: string; risk: number | null; transfers: number; amount: number };
export type Neighbors = { account: string; out: Neighbor[]; in: Neighbor[] };
export type CaseRow = {
  id: string; title: string; status: string; analysis_id: string | null; network_id: string | null;
  notes: string | null; created_by: string | null; created_at: string | null; updated_at: string | null;
};
export type CaseReport = {
  case: CaseRow; generated_at: string; dataset_id: string;
  network: { network_id: string; size: number; risk: number | null; mean_risk: number | null; p90_risk: number | null; coordination: number | null; internal_volume: number | null; first_tx?: string | null; last_tx?: string | null };
  accounts: { account_id: string; risk: number | null; components: Record<string, { score: number | null; weighted: number | null }>; factors: string[]; ev_depth: number | null; in_temporal_cycle: boolean | null; inflow: number | null; outflow: number | null }[];
  internal_edges: { source: string; target: string; count: number; amount: number }[];
  evidence: { chains: { accounts: string[]; hops: number; transaction_ids: string[] }[]; cycles: { accounts: string[]; hops: number; transaction_ids: string[] }[] };
  timeline: { timestamp: string | null; transaction_id: string; source: string; target: string; amount: number }[];
  timeline_truncated: boolean; caveats: string[];
};
export type AccountTransactions = {
  account_id: string; analysis_id: string; dataset_id: string; count: number;
  totals: { incoming_count: number; incoming_volume: number; outgoing_count: number; outgoing_volume: number };
  transactions: { transaction_id: string; source: string; destination: string; amount: number; timestamp: string | null; transaction_type: string; channel: string; direction: string }[];
};
export type ControlRow = {
  id: string; analysis_id: string; account_id: string; transaction_id: string | null;
  status: string; reason: string | null; updated_by: string | null; created_at: string | null; updated_at: string | null;
};
export type AdminLogin = { access_token: string; token_type: string; username: string; admin: boolean };

export type PathHit = {
  hops: number; total_hours: number;
  transfers: { transaction_id: string; source: string; target: string; amount: number; timestamp: string }[];
};
export type PathsResp = { note: string; paths: PathHit[] };

const q = encodeURIComponent;
async function uploadFile(file: File): Promise<{ dataset_id: string }> {
  const fd = new FormData();
  fd.append("file", file);
  const r = await fetch(`${API}/api/data/upload`, { method: "POST", body: fd });
  return parse<{ dataset_id: string }>(r);
}

export const api = {
  upload: uploadFile,
  runAnalysis: (dataset_id: string) =>
    post<{ analysis_id: string; dataset_id: string; networks: number }>("/api/analysis/run", { dataset_id }),
  analyses: () => get<AnalysisRow[]>("/api/analyses?limit=50"),
  overview: (aid: string) => get<Overview>(`/api/overview?analysis_id=${q(aid)}`),
  networks: (aid: string) => get<NetworkSummary[]>(`/api/networks?analysis_id=${q(aid)}`),
  network: (aid: string, nid: string) => get<NetworkDetail>(`/api/networks/${q(nid)}?analysis_id=${q(aid)}`),
  neighbors: (did: string, acct: string, limit = 15) =>
    get<Neighbors>(`/api/graph/accounts/${q(acct)}/neighbors?dataset_id=${q(did)}&limit=${limit}`),
  openCase: (aid: string, nid: string) => post<CaseRow>("/api/cases", { analysis_id: aid, network_id: nid }),
  paths: (did: string, s: string, t: string, hops = 4) =>
    get<PathsResp>(`/api/graph/paths?dataset_id=${q(did)}&source=${q(s)}&target=${q(t)}&max_hops=${hops}`),
  account: (aid: string, acct: string) => get<AccountCard>(`/api/accounts/${q(acct)}?analysis_id=${q(aid)}`),
  alerts: (aid: string, limit = 10) => get<AccountCard[]>(`/api/alerts?analysis_id=${q(aid)}&limit=${limit}`),
  accountTransactions: (aid: string, acct: string, limit = 50) =>
    get<AccountTransactions>(`/api/accounts/${q(acct)}/transactions?analysis_id=${q(aid)}&limit=${limit}`),
  cases: (status?: string) =>
    get<CaseRow[]>(`/api/cases?limit=100${status ? `&status=${q(status)}` : ""}`),
  caseDetail: (id: string) => get<CaseRow>(`/api/cases/${q(id)}`),
  caseReport: (id: string) => get<CaseReport>(`/api/cases/${q(id)}/report`),
  updateCase: (id: string, body: { status?: string; notes?: string; title?: string }) =>
    patch<CaseRow>(`/api/cases/${q(id)}`, body),
  adminLogin: (username: string, password: string) =>
    post<AdminLogin>("/api/admin/login", { username, password }),
  adminMe: (token: string) => getAuth<{ username: string; admin: boolean }>("/api/admin/me", token),
  controls: (aid: string) => get<ControlRow[]>(`/api/admin/controls?analysis_id=${q(aid)}`),
  holdAccount: (token: string, aid: string, acct: string, reason?: string) =>
    authPost<ControlRow>(`/api/admin/accounts/${q(acct)}/hold`, { analysis_id: aid, reason: reason || null }, token),
  releaseAccount: (token: string, aid: string, acct: string, reason?: string) =>
    authPost<ControlRow>(`/api/admin/accounts/${q(acct)}/release`, { analysis_id: aid, reason: reason || null }, token),
  reportRisk: (token: string, aid: string, acct: string, reason?: string) =>
    authPost<ControlRow>(`/api/admin/accounts/${q(acct)}/report-risk`, { analysis_id: aid, reason: reason || null }, token),
  holdTransaction: (token: string, aid: string, tx: string, reason?: string) =>
    authPost<ControlRow>(`/api/admin/transactions/${q(tx)}/hold`, { analysis_id: aid, reason: reason || null }, token),
};

/* ---- model evaluation (read-only view of experiments/results*.json) ---- */
export type EvalMetrics = {
  pr_auc: number | null; "precision@budget": number | null; "recall@budget": number | null;
  "f1@budget": number | null; "fpr@budget": number | null;
  flagged: number | null; tp: number | null; fp: number | null;
};
export type EvalRing = { best_jaccard: number | null; coverage: number | null; network: string | null };
export type EvalRun = { name: string; label: string; modified: string | null; data: string | null };
export type EvalResult = {
  name: string; label: string; modified: string | null; caveats: string[];
  results: {
    data?: string;
    n_accounts?: number; n_planted_mules?: number; alert_budget?: number; pipeline_seconds?: number;
    chain_params?: Record<string, number> | string; pt_window_s?: number;
    account_level: Record<string, EvalMetrics>;
    network_level?: {
      "network_recall@50%coverage": number | null; mean_best_jaccard: number | null;
      n_networks: number | null; mean_network_purity: number | null; per_ring: Record<string, EvalRing>;
    };
  };
};
export const evalApi = {
  runs: () => get<{ runs: EvalRun[] }>("/api/evaluation").then((r) => r.runs),
  run: (name: string) => get<EvalResult>(`/api/evaluation/${encodeURIComponent(name)}`),
};
