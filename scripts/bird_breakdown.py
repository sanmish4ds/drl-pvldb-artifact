#!/usr/bin/env python3
"""$0: BIRD dev EX by difficulty and by database for B0/B2/ORACLE (gold-error questions excluded as in paired_stats)."""
import json, collections
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
R = [json.loads(l) for l in open(ROOT / "results/claude/bird/records.jsonl")]
bad = {r["question_id"] for r in R if r["outcome"] in ("gold_error",)}
by = collections.defaultdict(lambda: collections.defaultdict(lambda: [0, 0]))
for r in R:
    if r["question_id"] in bad: continue
    for key in ("diff:" + r["difficulty"], "db:" + r["db"], "all"):
        x = by[key][r["setup"]]; x[0] += r["outcome"] == "delivered_correct"; x[1] += 1
out = {k: {s: {"n": v[1], "ex": v[0] / v[1]} for s, v in d.items()} for k, d in by.items()}
(ROOT / "results/bird_breakdown.json").write_text(json.dumps(out, indent=1))
for k in sorted(out): print(k, {s: (v["n"], round(100 * v["ex"], 1)) for s, v in out[k].items()})
print(collections.Counter(r["outcome"] for r in R))
