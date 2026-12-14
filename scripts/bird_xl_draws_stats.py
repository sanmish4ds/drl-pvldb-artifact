#!/usr/bin/env python3
"""Repeated sampled draws on BIRD-XL (Qwen2.5-7B, temperature 0.7, seeds 1-3; B0 vs DRLD), plus the temperature-0 run.
usage: bird_xl_draws_stats.py <records_t0.jsonl> <records_s1.jsonl> [...] -> results/bird_xl/draws_stats_q7.json"""
import json, statistics, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT / "scripts"))
from paired_stats import mcnemar, boot  # noqa
runs = []
for fn in sys.argv[1:]:
    S = {}
    for l in open(fn):
        r = json.loads(l)
        if r["cond"] in ("B0", "DRLD"): S.setdefault(r["cond"], {})[r["i"]] = r["outcome"] == "delivered_correct"
    common = set(S["B0"]) & set(S["DRLD"]); A = {i: S["B0"][i] for i in common}; B = {i: S["DRLD"][i] for i in common}
    x, y, p = mcnemar(A, B); n = len(common)
    runs.append({"file": fn, "n": n, "B0": sum(A.values()) / n, "DRLD": sum(B.values()) / n, "delta": (sum(B.values()) - sum(A.values())) / n,
                 "boot95": boot(A, B, B=10000, seed=0), "mcnemar_p": p})
d = [r["delta"] for r in runs]
out = {"runs": runs, "delta_mean": statistics.mean(d), "delta_sd": statistics.stdev(d) if len(d) > 1 else None,
       "B0_mean": statistics.mean(r["B0"] for r in runs), "DRLD_mean": statistics.mean(r["DRLD"] for r in runs)}
(ROOT / "results/bird_xl/draws_stats_q7.json").write_text(json.dumps(out, indent=1)); print(json.dumps(out, indent=1))
