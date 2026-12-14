#!/usr/bin/env python3
"""Paired stats on BIRD-XL (951-table merged BIRD+Spider catalog): every condition vs B0 and vs B2NH, DRLD vs DENSE.
usage: bird_xl_stats.py <tag> <records.jsonl>  -> results/bird_xl/xl_stats_<tag>.json (only questions answered in all conditions)"""
import json, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT / "scripts"))
from paired_stats import wilson, mcnemar, boot  # noqa
tag, fn = sys.argv[1], sys.argv[2]
S = {}
for l in open(fn):
    r = json.loads(l); S.setdefault(r["cond"], {})[r["i"]] = r
common = set.intersection(*(set(m) for m in S.values()))
ok = lambda c: {i: S[c][i]["outcome"] == "delivered_correct" for i in common}
res = {"tag": tag, "n_common": len(common), "per_cond": {}, "paired": {}}
for c, m in S.items():
    k = sum(ok(c).values()); n = len(common)
    res["per_cond"][c] = {"n": n, "ex": k / n, "wilson95": wilson(k, n), "covering": sum(m[i]["covering"] for i in common) / n,
        "exec": sum(m[i]["outcome"] in ("delivered_correct", "delivered_incorrect") for i in common) / n,
        "ctx_o200k": sum(m[i]["ctx_o200k"] for i in common) / n, "n_answered_total": len(m)}
for a, b in [("B0", x) for x in ("B2NH", "DENSE", "HYB", "DRLD")] + [("B2NH", x) for x in ("DENSE", "HYB", "DRLD")] + [("DENSE", "DRLD")] + [(a, x) for x in ("JAR", "CRUSH") for a in ("B0", "DENSE", "DRLD")]:
    if a in S and b in S:
        A, B = ok(a), ok(b); x, y, p = mcnemar(A, B)
        res["paired"][f"{b} vs {a}"] = {"delta": (sum(B.values()) - sum(A.values())) / len(common), "boot95": boot(A, B, B=10000, seed=0),
                                        f"{a}_only": x, f"{b}_only": y, "mcnemar_p": p}
(ROOT / f"results/bird_xl/xl_stats_{tag}.json").write_text(json.dumps(res, indent=1))
for c, e in res["per_cond"].items(): print(f"{c:6s} EX {100*e['ex']:.1f} cov {100*e['covering']:.1f} exec {100*e['exec']:.1f} ctx {e['ctx_o200k']:.0f} (answered {e['n_answered_total']})")
for k, v in res["paired"].items(): print(f"  {k}: {100*v['delta']:+.1f} [{100*v['boot95'][0]:+.1f},{100*v['boot95'][1]:+.1f}] p={v['mcnemar_p']:.2g}")
