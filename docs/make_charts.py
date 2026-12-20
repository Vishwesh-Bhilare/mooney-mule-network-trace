"""Draw the README charts from the real experiment output.

    python docs/make_charts.py        # reads experiments/results.json, writes docs/img/*.svg

Charts are SVG (small, sharp, diff-friendly). Re-run after `./run.sh eval`.
"""
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "img"
OUT.mkdir(parents=True, exist_ok=True)
R = json.loads((ROOT / "experiments" / "results.json").read_text())

TEAL, GREY, LIGHT, INK = "#0f766e", "#9aa3ad", "#cbd5dc", "#1f2933"
plt.rcParams.update({
    "svg.fonttype": "none", "svg.hashsalt": "trace", "font.family": "sans-serif",
    "font.sans-serif": ["Helvetica", "Arial", "DejaVu Sans"], "font.size": 11,
    "axes.edgecolor": LIGHT, "axes.labelcolor": INK, "text.color": INK,
    "xtick.color": INK, "ytick.color": INK, "figure.facecolor": "white", "axes.facecolor": "white",
})

SHORT = {
    "E1 rule-based baseline": "Rule-based baseline",
    "E2 behavioural ML (Isolation Forest, Sb)": "Behaviour only (Isolation Forest)",
    "E3 graph intelligence (Sg)": "Graph structure only",
    "E4 TRACE hybrid (TAMR)": "TRACE (all four signals)",
    "ablation: temporal pass-through only (St)": "Pass-through timing only",
    "ablation: chain only (Sf)": "Forwarding chain only",
}
A = R["account_level"]


def save(fig, name):
    fig.savefig(OUT / name, format="svg", bbox_inches="tight", metadata={"Date": None})
    plt.close(fig)
    print("wrote", OUT / name)


def clean(ax):
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    ax.tick_params(length=0)


# 1. PR-AUC by method
rows = sorted(A.items(), key=lambda kv: kv[1]["pr_auc"])
fig, ax = plt.subplots(figsize=(8, 3.6))
vals = [v["pr_auc"] for _, v in rows]
bars = ax.barh([SHORT[k] for k, _ in rows], vals, color=[TEAL if k.startswith("E4") else GREY for k, _ in rows], height=0.62)
for b, v in zip(bars, vals):
    ax.text(v + 0.012, b.get_y() + b.get_height() / 2, f"{v:.2f}", va="center", fontsize=10)
ax.set_xlim(0, 1.1)
ax.set_xlabel("PR-AUC (higher is better)")
ax.set_title("How well each method ranks the planted mule accounts", loc="left", fontsize=12, fontweight="bold")
clean(ax)
save(fig, "results-prauc.svg")

# 2. precision and recall at the alert budget
main = [k for k in A if k.startswith("E")]
fig, ax = plt.subplots(figsize=(8, 3.6))
x = range(len(main))
w = 0.36
p = [A[k]["precision@budget"] for k in main]
r = [A[k]["recall@budget"] for k in main]
b1 = ax.bar([i - w / 2 for i in x], p, w, label="Precision", color=TEAL)
b2 = ax.bar([i + w / 2 for i in x], r, w, label="Recall", color=LIGHT)
for bars in (b1, b2):
    for b in bars:
        ax.text(b.get_x() + b.get_width() / 2, b.get_height() + 0.015, f"{b.get_height():.2f}", ha="center", fontsize=9.5)
ax.set_xticks(list(x))
ax.set_xticklabels([SHORT[k].replace(" (", "\n(") for k in main], fontsize=9.5)
ax.set_ylim(0, 1.12)
ax.set_title(f"What the top {R['alert_budget']:.0%} of accounts by score actually catch", loc="left", fontsize=12, fontweight="bold")
ax.legend(frameon=False, loc="upper left", ncol=2, bbox_to_anchor=(0, 0.97))
clean(ax)
save(fig, "results-alerts.svg")

# 3. how well each planted ring was recovered as one network
rings = R["network_level"]["per_ring"]
names = list(rings)
fig, ax = plt.subplots(figsize=(8, 3.2))
vals = [rings[n]["best_jaccard"] for n in names]
bars = ax.bar(names, vals, color=TEAL, width=0.6)
for b, v in zip(bars, vals):
    ax.text(b.get_x() + b.get_width() / 2, v + 0.02, f"{v:.2f}", ha="center", fontsize=10)
ax.set_ylim(0, 1.1)
ax.set_ylabel("Overlap with the detected network")
ax.set_title("Each planted ring was found inside one network (coverage 100% for all six)", loc="left", fontsize=12, fontweight="bold")
ax.tick_params(axis="x", labelsize=9.5)
clean(ax)
save(fig, "results-rings.svg")
