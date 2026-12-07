export const HIGH = 70;
export const REVIEW = 50;
export const riskColor = (r: number) => (r >= HIGH ? "#ef4444" : r >= REVIEW ? "#f5a524" : "#0891b2");
export const inr = (v: number) => `₹${Math.round(v).toLocaleString("en-IN")}`;

const PALETTE = ["#0891b2", "#8b5cf6", "#059669", "#db2777", "#d97706", "#2563eb", "#e11d48", "#65a30d"];
export const commColor = (c: number | null) => (c === null || c === undefined ? "#7d8ca8" : PALETTE[Math.abs(Math.round(c)) % PALETTE.length]);
