export const HIGH = 70;
export const REVIEW = 50;
export const riskColor = (r: number) => (r >= HIGH ? "#ef4444" : r >= REVIEW ? "#f5a524" : "#22d3ee");
export const inr = (v: number) => `₹${Math.round(v).toLocaleString("en-IN")}`;

const PALETTE = ["#22d3ee", "#a78bfa", "#34d399", "#f472b6", "#fbbf24", "#60a5fa", "#fb7185", "#a3e635"];
export const commColor = (c: number | null) => (c === null || c === undefined ? "#7d8ca8" : PALETTE[Math.abs(Math.round(c)) % PALETTE.length]);
