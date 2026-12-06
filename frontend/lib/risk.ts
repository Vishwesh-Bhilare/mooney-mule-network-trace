export const HIGH = 70;
export const REVIEW = 50;
export const riskColor = (r: number) => (r >= HIGH ? "#ef4444" : r >= REVIEW ? "#f5a524" : "#22d3ee");
export const inr = (v: number) => `₹${Math.round(v).toLocaleString("en-IN")}`;
