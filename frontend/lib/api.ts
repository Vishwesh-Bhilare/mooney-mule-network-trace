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
  top_networks: { network_id: string; size: number; risk: number; coordination: number | null }[];
  top_accounts: { account_id: string; risk: number }[];
  daily_activity: { date: string; transactions: number; volume: number }[];
  note: string;
};
export type NetworkSummary = {
  network_id: string; size: number; risk: number; mean_risk: number; p90_risk: number;
  coordination: number; internal_volume: number; member_count: number;
};
export type AccountCard = {
  account_id: string; risk: number;
  components: Record<"Sg" | "Sb" | "St" | "Sf", { score: number; weighted: number }>;
  factors: string[]; chain_evidence_tx_ids: string[]; cycle_evidence_tx_ids: string[]; community: number | null;
};
export type NetworkDetail = Omit<NetworkSummary, "member_count"> & {
  accounts: AccountCard[];
  edges: { source: string; target: string; count: number; amount: number; transaction_ids: string[] }[];
  caveat: string;
};
export type Neighbor = { account: string; risk: number | null; transfers: number; amount: number };
export type Neighbors = { account: string; out: Neighbor[]; in: Neighbor[] };
export type CaseRow = { id: string; title: string; status: string };

export type PathHit = {
  hops: number; total_hours: number;
  transfers: { transaction_id: string; source: string; target: string; amount: number; timestamp: string }[];
};
export type PathsResp = { note: string; paths: PathHit[] };

const q = encodeURIComponent;
export const api = {
  analyses: () => get<AnalysisRow[]>("/api/analyses?limit=50"),
  overview: (aid: string) => get<Overview>(`/api/overview?analysis_id=${q(aid)}`),
  networks: (aid: string) => get<NetworkSummary[]>(`/api/networks?analysis_id=${q(aid)}`),
  network: (aid: string, nid: string) => get<NetworkDetail>(`/api/networks/${q(nid)}?analysis_id=${q(aid)}`),
  neighbors: (did: string, acct: string, limit = 15) =>
    get<Neighbors>(`/api/graph/accounts/${q(acct)}/neighbors?dataset_id=${q(did)}&limit=${limit}`),
  openCase: (aid: string, nid: string) => post<CaseRow>("/api/cases", { analysis_id: aid, network_id: nid }),
  paths: (did: string, s: string, t: string, hops = 4) =>
    get<PathsResp>(`/api/graph/paths?dataset_id=${q(did)}&source=${q(s)}&target=${q(t)}&max_hops=${hops}`),
};
