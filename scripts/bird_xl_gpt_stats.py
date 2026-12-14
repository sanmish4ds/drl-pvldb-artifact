#!/usr/bin/env python3
"""gpt-5.4 on BIRD-XL: per-condition EX (Wilson), paired vs gpt B0, and vs the SAME condition with Qwen2.5-7B.
usage: bird_xl_gpt_stats.py <gpt_records.jsonl> <q7_records.jsonl> -> results/bird_xl/xl_stats_gpt54.json"""
import json, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT / "scripts"))
from paired_stats import wilson, mcnemar, boot  # noqa
def load(fn):
    S = {}
    for l in open(fn):
        r = json.loads(l); S.setdefault(r["cond"], {})[r["i"]] = r
    return S
G, Q = load(sys.argv[1]), load(sys.argv[2])
conds = [c for c in ("B0", "B2NH", "DENSE", "HYB", "DRLD") if c in G]
common = set.intersection(*(set(G[c]) for c in conds), *(set(Q[c]) for c in conds))
ok = lambda S, c: {i: S[c][i]["outcome"] == "delivered_correct" for i in common}
n = len(common); res = {"n_common": n, "gpt54": {}, "gpt_vs_gptB0": {}, "gpt_vs_q7_same": {}, "q7": {}}
for c in conds:
    k = sum(ok(G, c).values()); k7 = sum(ok(Q, c).values())
    res["gpt54"][c] = {"ex": k / n, "wilson95": wilson(k, n), "covering": sum(G[c][i]["covering"] for i in common) / n,
        "exec": sum(G[c][i]["outcome"] in ("delivered_correct", "delivered_incorrect") for i in common) / n,
        "unparseable": sum(G[c][i]["outcome"] == "unparseable" for i in common)}
    res["q7"][c] = {"ex": k7 / n, "wilson95": wilson(k7, n)}
def pr(A, B):
    x, y, p = mcnemar(A, B); return {"delta": (sum(B.values()) - sum(A.values())) / n, "boot95": boot(A, B, B=10000, seed=0), "a_only": x, "b_only": y, "mcnemar_p": p}
for c in conds:
    if c != "B0": res["gpt_vs_gptB0"][c] = pr(ok(G, "B0"), ok(G, c))
    res["gpt_vs_q7_same"][c] = pr(ok(Q, c), ok(G, c))
res["gpt_DRLD_vs_DENSE"] = pr(ok(G, "DENSE"), ok(G, "DRLD"))
(ROOT / "results/bird_xl/xl_stats_gpt54.json").write_text(json.dumps(res, indent=1))
for c in conds:
    e = res["gpt54"][c]; print(f"gpt54 {c:6s} EX {100*e['ex']:.1f} [{100*e['wilson95'][0]:.1f},{100*e['wilson95'][1]:.1f}] cov {100*e['covering']:.1f} exec {100*e['exec']:.1f} unparse {e['unparseable']} | q7 {100*res['q7'][c]['ex']:.1f}")
for k in ("gpt_vs_gptB0", "gpt_vs_q7_same"):
    for c, v in res[k].items(): print(f"  {k} {c}: {100*v['delta']:+.1f} [{100*v['boot95'][0]:+.1f},{100*v['boot95'][1]:+.1f}] p={v['mcnemar_p']:.2g}")
v = res["gpt_DRLD_vs_DENSE"]; print(f"  gpt DRLD vs DENSE: {100*v['delta']:+.1f} [{100*v['boot95'][0]:+.1f},{100*v['boot95'][1]:+.1f}] p={v['mcnemar_p']:.2g}")
