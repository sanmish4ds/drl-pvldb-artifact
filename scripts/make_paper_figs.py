#!/usr/bin/env python3
"""Regenerate every data figure of paper/main.tex from committed result JSONs (no LLM calls)."""
import json
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
ROOT = Path(__file__).resolve().parents[1]; P = ROOT / "paper"
plt.rcParams.update({"font.size": 7, "axes.titlesize": 7, "legend.fontsize": 6, "pdf.fonttype": 42, "ps.fonttype": 42,
                     "font.family": "serif", "axes.spines.top": False, "axes.spines.right": False})
A = json.loads((ROOT / "results/paper_v20_analysis.json").read_text())
S = json.loads((ROOT / "results/claude/paired_stats.json").read_text())["suite"]
recs = [json.loads(l) for l in open(ROOT / "results/claude/paired_pg_final/records.jsonl")]
SET = ["B0", "B1", "LEX", "B2", "B2NH", "B3", "ORACLE"]
LAB = {"B0": "B0 full", "B1": "B1-hint", "LEX": "Lex top-$k$", "B2": "B2 router", "B2NH": "B2 hint-free", "B3": "B3 admit+repair", "ORACLE": "Oracle"}
COL = {"B0": "#444444", "B1": "#8c6d31", "LEX": "#9e9ac8", "B2": "#3182bd", "B2NH": "#6baed6", "B3": "#08519c", "ORACLE": "#31a354"}

# Fig: context tokens vs EX
tok = {s: sum(r["context_tokens_o200k"] for r in recs if r["setup"] == s) / 1000 for s in SET}
fig, ax = plt.subplots(figsize=(3.3, 1.9))
for s in SET:
    ex = S["per_setup"][s]["ex"] * 100; lo, hi = [x * 100 for x in S["per_setup"][s]["ex_wilson95"]]
    ax.errorbar(tok[s], ex, yerr=[[ex - lo], [hi - ex]], fmt="o", ms=3.5, color=COL[s], capsize=1.5, lw=0.8)
    off, ha = {"B0": ((-6, 6), "right"), "B1": ((6, 2), "left"), "LEX": ((-22, -10), "right"), "B2": ((14, -12), "left"),
               "B2NH": ((-22, 10), "right"), "B3": ((14, 2), "left"), "ORACLE": ((6, 2), "left")}[s]
    ax.annotate(LAB[s], (tok[s], ex), xytext=off, textcoords="offset points", ha=ha, va="center", fontsize=6, color=COL[s],
                arrowprops=dict(arrowstyle="-", lw=0.4, color=COL[s]) if s in ("LEX", "B2", "B2NH", "B3") else None)
ax.set_xscale("log"); ax.set_xlim(25, 3500); ax.set_ylim(42, 62)
ax.set_xlabel("mean schema-context tokens per question (o200k, log)"); ax.set_ylabel("EX (%) [95% Wilson]")
fig.tight_layout(pad=0.3); fig.savefig(P / "fig_context_ex.pdf"); plt.close(fig)

# Fig: EX by tier
fig, ax = plt.subplots(figsize=(3.3, 1.75)); w = 0.115
for i, s in enumerate(SET):
    for t in ("1", "2", "3"):
        e = A["ex_by_tier"][s][t]; ex = e["ex"] * 100; lo, hi = [x * 100 for x in e["wilson95"]]
        x = int(t) - 1 + (i - 3) * w
        ax.bar(x, ex, w * 0.95, color=COL[s], label=LAB[s] if t == "1" else None)
        ax.errorbar(x, ex, yerr=[[ex - lo], [hi - ex]], fmt="none", ecolor="black", lw=0.4, capsize=0.8)
ax.set_xticks([0, 1, 2]); ax.set_xticklabels(["Tier 1 (10 tables)", "Tier 2 (48-52)", "Tier 3 (168-177)"])
ax.set_ylabel("EX (%)"); ax.set_ylim(0, 78)
ax.legend(ncol=4, loc="upper center", bbox_to_anchor=(0.5, 1.30), frameon=False, handlelength=1, columnspacing=0.8)
fig.tight_layout(pad=0.3); fig.savefig(P / "fig_ex_by_tier.pdf"); plt.close(fig)

# Fig: outcome decomposition
parts = [("correct", "correct", "#31a354"), ("wrong_covering", "wrong, context covers $T(q)$", "#fdae6b"),
         ("wrong_noncovering", "wrong, context misses a gold table", "#d94801"), ("exec_error", "execution error", "#969696"),
         ("no_sql_or_rejected", "no SQL / rejected", "#252525")]
fig, ax = plt.subplots(figsize=(3.3, 2.05))
for i, s in enumerate(SET):
    left = 0
    for k, lab, c in parts:
        v = A["outcomes"][s].get(k, 0) / 10
        ax.barh(i, v, left=left, color=c, height=0.7, label=lab if i == 0 else None)
        left += v
ax.set_yticks(range(len(SET))); ax.set_yticklabels([LAB[s] for s in SET]); ax.invert_yaxis()
ax.set_xlabel("share of the 1,000 questions (%)"); ax.set_xlim(0, 100)
ax.legend(ncol=2, loc="upper center", bbox_to_anchor=(0.40, 1.42), frameon=False, handlelength=1, columnspacing=0.8)
fig.tight_layout(pad=0.3); fig.savefig(P / "fig_outcomes.pdf"); plt.close(fig)

# Fig: scale isolation
D = json.loads((ROOT / "results/scale_isolation.json").read_text())["results"]
N = [0, 10, 50, 100, 250, 500, 1000]; xs = [n + 5 for n in N]
fig, axs = plt.subplots(1, 3, figsize=(3.4, 1.45), sharey=True)
for ax, (c, fk, title) in zip(axs, [("0.0", "1.0", "no collisions, FKs 100%"), ("0.2", "1.0", "20% collide, FKs 100%"), ("0.2", "0.5", "20% collide, FKs 50%")]):
    for r, lab, col, ls in (("DRL", "router", "#3182bd", "-"), ("LEX@budget", "lexical top-$k$", "#9e9ac8", "--")):
        ax.plot(xs, [100 * D[f"n={n}|collide={c}|fk_visible={fk}|{r}"]["all_gold_recall"] for n in N], ls, marker="o", ms=2, lw=0.9, color=col, label=lab)
    ax.set_xscale("log"); ax.set_title(title, fontsize=5.8); ax.set_xticks([5, 55, 1005]); ax.set_xticklabels(["0", "50", "1000"])
    ax.set_xlabel("added tables $N$", fontsize=6)
axs[0].set_ylabel("all-gold recall (%)"); axs[0].set_ylim(60, 100)
axs[0].legend(loc="lower left", frameon=False, fontsize=5.5)
fig.tight_layout(pad=0.25, w_pad=0.3); fig.savefig(P / "fig_scale.pdf"); plt.close(fig)
print("ok", tok)
