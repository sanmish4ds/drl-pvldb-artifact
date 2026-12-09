#!/usr/bin/env python3
"""All setups vs B0 (and B2NH vs LEX) on the claude-sonnet-5-5 suite run: paired bootstrap (B=10000, seed 0) + exact McNemar."""
import json, math, random
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
by = {}
for l in open(ROOT / "results/claude/paired_pg_final/records.jsonl"):
    r = json.loads(l); by.setdefault(r["setup"], {})[r["qid"]] = r["outcome"] == "delivered_correct"
def cmp(a, b):
    q = sorted(by[a]); x = [by[a][i] for i in q]; y = [by[b][i] for i in q]; n = len(q)
    d = sum(x) / n - sum(y) / n; rnd = random.Random(0); bs = []
    for _ in range(10000):
        idx = [rnd.randrange(n) for _ in range(n)]; bs.append(sum(x[i] - y[i] for i in idx) / n)
    bs.sort(); bo = sum(1 for i in range(n) if y[i] and not x[i]); ao = sum(1 for i in range(n) if x[i] and not y[i]); m = ao + bo
    p = min(1.0, 2 * sum(math.comb(m, k) for k in range(min(ao, bo) + 1)) / 2 ** m) if m else 1.0
    return {"delta": d, "boot95": [bs[249], bs[9749]], f"{a}_only": ao, f"{b}_only": bo, "mcnemar_p": p}
out = {f"{s} vs B0": cmp(s, "B0") for s in ["B1", "LEX", "B2", "B2NH", "B3", "ORACLE"]}
out["B2NH vs LEX"] = cmp("B2NH", "LEX"); out["B2 vs LEX"] = cmp("B2", "LEX"); out["B3 vs B2"] = cmp("B3", "B2"); out["ORACLE vs B2"] = cmp("ORACLE", "B2")
(ROOT / "results/paired_vs_b0.json").write_text(json.dumps(out, indent=1)); print(json.dumps(out, indent=1))
