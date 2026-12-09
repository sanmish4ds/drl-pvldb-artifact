#!/usr/bin/env python3
"""LaTeX table rows for the retriever comparison (suite, k=10) from results/dense/dense_stats_{q14,q7}.json."""
import json
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
def p(x): return "<.001" if x < 0.001 else f"{x:.2f}".lstrip("0") if x < 0.995 else "1"
rows = [("B0", "Full catalog"), ("B2NH@10", "DRL router"), ("DENSE@10", "Dense (bge-m3)"), ("HYB@10", "Hybrid BM25+dense"), ("DRLD@10", "DRL over dense")]
S = {t: json.load(open(ROOT / f"results/dense/dense_stats_{t}.json")) for t in ("q14", "q7")}
def cell(t, s, ref):
    e = S[t]["per_setup"][s]
    if s == "B0": return f"{100*e['ex']:.1f} & --"
    v = S[t]["paired"][f"{s} vs {ref}"]; return f"{100*e['ex']:.1f} & ${100*v['delta']:+.1f}$ ({p(v['mcnemar_p'])})"
for s, name in rows:
    e = S["q14"]["per_setup"][s]
    cov = "100" if s == "B0" else f"{100*e['covering']:.1f}"
    b3 = {"B0": None, "B2NH@10": "B3NH@10"}.get(s, s.replace("@10", "+B3@10"))
    line = f"{name} & {e['ctx_tokens_mean']:,.0f} & {cov} & " + " & ".join(cell(t, s, "B0") for t in ("q14", "q7"))
    print(line + r"\\")
    if b3:
        print(f"\\quad + admission, repair & & & " + " & ".join(cell(t, b3, "B0") for t in ("q14", "q7")) + r"\\")
for t in ("q14", "q7"):
    for k, v in S[t]["paired"].items():
        print(t, k, f"{100*v['delta']:+.1f} p={v['mcnemar_p']:.2g} disc", [x for kk, x in v.items() if kk.endswith('_only')])
