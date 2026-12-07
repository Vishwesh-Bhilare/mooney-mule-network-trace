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

/* ---- admin queue + cyber-crime complaints (flagged networks only) ---- */
export type AdminQueueRow = {
  network_id: string; size: number; risk: number; mean_risk: number | null; p90_risk: number | null;
  coordination: number | null; internal_volume: number | null; internal_transfers: number;
  accounts: { account_id: string; risk: number | null; control_status: string | null }[];
  primary_subject_account_id: string | null;
  controls_summary: Record<string, number>;
  latest_complaint: { id: string; status: string; complaint_ref: string | null; primary_subject_account_id: string | null; created_at: string | null } | null;
};
export type AttentionAccount = {
  account_id: string; risk: number | null;
  components: Record<string, number | null>; factors: string[];
  ev_depth: number | null; in_temporal_cycle: boolean | null; in_sum: number | null; out_sum: number | null;
  attention_received: number | null; attention_influence: number; influence_rank: number;
};
export type AttentionPair = {
  from_account: string; to_account: string; attention: number;
  observed_transfer: { count: number; amount: number; transaction_ids: string[] } | null;
};
export type ComplaintReport = {
  complaint_id?: string;
  model: { kind: string; layers: number; heads: number; d_model: number; trained_on_labelled_complaints: boolean; feature_names: string[]; method: string };
  prediction: { network_id: string; size: number; risk: number | null; band: string; mean_risk: number | null; p90_risk: number | null; coordination: number | null; internal_volume: number | null };
  summary: string; primary_subject_account_id: string;
  accounts: AttentionAccount[]; top_attention_pairs: AttentionPair[];
  evidence: { chains: { accounts: string[]; hops: number; transaction_ids: string[] }[]; cycles: { accounts: string[]; hops: number; transaction_ids: string[] }[] };
  timeline: { timestamp: string | null; transaction_id: string; source: string; target: string; amount: number }[];
  timeline_total: number;
  recommended_actions: string[]; caveats: string[];
  verification_checklist: { key: string; label: string }[];
};
export type ComplaintRow = {
  id: string; analysis_id: string; network_id: string; network_alert_id: string | null;
  primary_subject_account_id: string | null; status: string;
  report: ComplaintReport; report_markdown: string | null;
  checklist: Record<string, boolean>; verification_notes: string | null;
  verified_by: string | null; verified_at: string | null;
  complaint_ref: string | null; external_reference: string | null; filing_notes: string | null;
  filed_by: string | null; filed_at: string | null;
  created_by: string | null; created_at: string | null; updated_at: string | null;
};
export type NetworkHoldResult = {
  network_id: string; analysis_id: string; status: string; accounts_updated: number; controls: ControlRow[];
};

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
  adminQueue: (token: string, aid: string, minRisk = 50) =>
    getAuth<AdminQueueRow[]>(`/api/admin/queue?analysis_id=${q(aid)}&min_risk=${minRisk}`, token),
  holdNetwork: (token: string, aid: string, nid: string, reason?: string) =>
    authPost<NetworkHoldResult>(`/api/admin/networks/${q(nid)}/hold`, { analysis_id: aid, reason: reason || null }, token),
  releaseNetwork: (token: string, aid: string, nid: string, reason?: string) =>
    authPost<NetworkHoldResult>(`/api/admin/networks/${q(nid)}/release`, { analysis_id: aid, reason: reason || null }, token),
  generateComplaint: (token: string, aid: string, nid: string) =>
    authPost<ComplaintRow>(`/api/admin/networks/${q(nid)}/attention-report`, { analysis_id: aid }, token),
  latestComplaint: (token: string, aid: string, nid: string) =>
    getAuth<ComplaintRow>(`/api/admin/networks/${q(nid)}/complaint?analysis_id=${q(aid)}`, token),
  complaint: (token: string, id: string) => getAuth<ComplaintRow>(`/api/admin/complaints/${q(id)}`, token),
  verifyComplaint: (token: string, id: string, body: { decision: string; notes?: string; checklist?: Record<string, boolean> }) =>
    authPost<ComplaintRow>(`/api/admin/complaints/${q(id)}/verify`, body, token),
  fileComplaint: (token: string, id: string, externalReference?: string, notes?: string) =>
    authPost<ComplaintRow>(`/api/admin/complaints/${q(id)}/file`, { external_reference: externalReference || null, notes: notes || null }, token),
  complaintReportText: async (token: string, id: string): Promise<string> => {
    const r = await fetch(`${API}/api/admin/complaints/${q(id)}/report?format=md`, { headers: { Authorization: `Bearer ${token}` } });
    if (!r.ok) throw new Error(`${r.status}: ${(await r.json().catch(() => ({}))).detail ?? r.statusText}`);
    return r.text();
  },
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
/* ---- fund-flow simulation ---- */
export type SimMode = "direct" | "layered" | "fan_in" | "scatter_gather" | "tree";
export type SimParams = {
  mode: SimMode; total_amount: number;
  intermediaries?: number; source_count?: number; split_count?: number;
  retention_pct?: number; delay_hours?: number; repeats?: number; tree_depth?: number;
};
export type SimAccount = {
  id: string; label: string; role: string; initial_balance: number; final_balance: number;
  inflow: number; outflow: number; retained: number; in_n: number; out_n: number;
  indeg: number; outdeg: number; fwd_frac: number; fwd_n: number; dwell_med_h: number | null;
  chain_depth: number; betweenness: number; score: number;
  col?: number; row?: number; /* layout hints from the simulator: flow level + position in level */
};
export type SimResult = {
  params: Required<Omit<SimParams, "mode">> & { mode: SimMode };
  mode_label: string;
  transactions: { transaction_id: string; source: string; destination: string; amount: number; timestamp: string }[];
  edges: { source: string; target: string; amount: number; count: number }[];
  accounts: SimAccount[];
  prediction: {
    score: number; band: string; verdict: string;
    components: Record<string, { score: number; weight: number; weighted: number }>;
    factors: string[];
  };
  metrics: {
    transfers: number; accounts: number; longest_chain_hops: number; longest_static_path_hops: number;
    total_volume: number; delivered_to_destination: number; retained_by_intermediaries: number;
    median_dwell_hours: number | null; intermediaries: number; max_indeg: number; max_outdeg: number;
  };
  caveat: string;
};
export const simApi = {
  modes: () => get<{ modes: { id: SimMode; label: string; blurb: string }[] }>("/api/simulate/modes"),
  simulate: (p: SimParams) => post<SimResult>("/api/simulate", p),
};

/* ---- route tracker: select a path on the account graph, track it down ---- */
export type RouteGraph = {
  analysis_id: string; network_id: string | null; truncated: boolean; total_accounts: number;
  nodes: { account_id: string; risk: number; components: Record<"Sg" | "Sb" | "St" | "Sf", number | null>; community: number | null }[];
  edges: { source: string; target: string; count: number; amount: number }[];
};
export type RouteHop = {
  from: string; to: string; count: number; amount: number; first: string | null; last: string | null;
  observed: boolean; transfers_truncated: boolean;
  transfers: { transaction_id: string; amount: number; timestamp: string | null }[];
};
export type RouteAccount = {
  account_id: string; position: number; role: string; risk: number;
  components: Record<"Sg" | "Sb" | "St" | "Sf", number | null>;
  route_in: number; route_out: number; retained_on_route: number;
  chain_depth: number; fwd_frac: number; dwell_med_h: number | null; betweenness_pct: number | null;
};
export type RouteExpansion = { account_id: string; distance: number; via: string; amount: number; count: number; risk: number | null };
export type RouteResult = {
  analysis_id: string; mode: string; requested_path: string[] | null; resolved_path: string[];
  resolution: string;
  bridged_segments: { from: string; to: string; via: string[]; method: string }[];
  missing_hops: [string, string][];
  hops: RouteHop[]; accounts: RouteAccount[]; upstream: RouteExpansion[]; downstream: RouteExpansion[];
  prediction: {
    score: number; band: string; verdict: string;
    components: Record<string, { score: number; weight: number; weighted: number }>;
    factors: string[];
  };
  metrics: {
    accounts: number; intermediaries: number; route_hops: number; observed_hops: number;
    route_volume: number; delivered_to_destination: number; retained_by_intermediaries: number;
    longest_chain_hops: number; temporal_path_found: boolean; span_hours: number | null; median_dwell_hours: number | null;
  };
  caveat: string;
};
export const routeApi = {
  graph: (aid: string, networkId?: string | null) =>
    get<RouteGraph>(`/api/route/graph?analysis_id=${q(aid)}${networkId ? `&network_id=${q(networkId)}` : ""}`),
  track: (body: { analysis_id: string; path?: string[]; source?: string; destination?: string }) =>
    post<RouteResult>("/api/route/track", body),
};

export const evalApi = {
  runs: () => get<{ runs: EvalRun[] }>("/api/evaluation").then((r) => r.runs),
  run: (name: string) => get<EvalResult>(`/api/evaluation/${encodeURIComponent(name)}`),
};
