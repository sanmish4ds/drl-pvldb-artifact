#!/usr/bin/env python3
"""Paired stats: dense / hybrid / DRL-over-dense retrievers (k=10) against B0, hint-free DRL (B2NH@10) and
hint-free DRL+admission+repair (B3NH@10), same model, questions, prompt and harness.
usage: dense_stats.py <tag q14|q7>  -> results/dense/dense_stats_<tag>.json"""
import json, os, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT / "scripts"))
from paired_stats import wilson, mcnemar, boot  # noqa
tag = sys.argv[1]
BASE = {"q14": "results/allowlist_fix/q14/records.jsonl", "q7": "results/q7/suite/records.jsonl"}[tag]
MODEL = {"q14": "qwen2.5:14b-instruct (7cdf5a0187d5)", "q7": "qwen2.5:7b-instruct (845dbda0ea48)"}[tag]
S = {}
for f in (BASE, os.environ.get("DENSE_SCORED", f"results/dense/scored_{tag}/records.jsonl")):
    for l in open(ROOT / f):
        r = json.loads(l); s = {"B2": "B2@10", "B2NH": "B2NH@10", "B3NH": "B3NH@10"}.get(r["setup"], r["setup"])
        S.setdefault(s, {})[r["qid"]] = r
ok = lambda m: {k: r["outcome"] == "delivered_correct" for k, r in m.items()}
res = {"model": MODEL, "per_setup": {}, "paired": {}}
b0 = ok(S["B0"])
for s, m in S.items():
    n = len(m); k = sum(ok(m).values()); e = {"n": n, "ex": k / n, "wilson95": wilson(k, n),
        "exec": sum(r["outcome"] in ("delivered_correct", "delivered_incorrect") for r in m.values()) / n,
        "ctx_tokens_mean": sum(r.get("context_tokens_o200k", 0) for r in m.values()) / n}
    if s != "B0":
        cv = [q for q, r in m.items() if r["route"]["covering"]]; nc = [q for q in m if q not in set(cv)]
        e.update(covering=len(cv) / n, join_safe=sum(r["route"]["join_safe"] for r in m.values()) / n,
                 ex_cov=sum(ok(m)[q] for q in cv) / max(1, len(cv)), B0_on_cov=sum(b0[q] for q in cv) / max(1, len(cv)),
                 ex_noncov=sum(ok(m)[q] for q in nc) / max(1, len(nc)), B0_on_noncov=sum(b0[q] for q in nc) / max(1, len(nc)))
    if s.endswith("+B3@10") or s == "B3NH@10":
        e["final_rejected"] = sum(r["outcome"] == "rejected" for r in m.values()); e["repair_turns"] = sum(bool(r.get("n_repairs")) for r in m.values())
    res["per_setup"][s] = e
pairs = []
for X in ("DENSE", "HYB", "DRLD"):
    pairs += [("B0", f"{X}@10"), ("B2NH@10", f"{X}@10"), ("B0", f"{X}+B3@10"), ("B3NH@10", f"{X}+B3@10"), (f"{X}@10", f"{X}+B3@10")]
pairs += [("DENSE@10", "DRLD@10"), ("DENSE+B3@10", "DRLD+B3@10"), ("B0", "B2NH@10"), ("B0", "B3NH@10"), ("B2NH@10", "B3NH@10")]
for a, b in pairs:
    if a not in S or b not in S: continue
    A, B = ok(S[a]), ok(S[b]); ks = set(A) & set(B); x, y, p = mcnemar({k: A[k] for k in ks}, {k: B[k] for k in ks})
    res["paired"][f"{b} vs {a}"] = {"n": len(ks), "delta": (sum(B[k] for k in ks) - sum(A[k] for k in ks)) / len(ks),
        "boot95": boot({k: A[k] for k in ks}, {k: B[k] for k in ks}, B=10000, seed=0), f"{a}_only": x, f"{b}_only": y, "mcnemar_p": p}
(ROOT / f"results/dense/dense_stats_{tag}.json").write_text(json.dumps(res, indent=1))
for s, e in res["per_setup"].items():
    print(f"{s:12s} n={e['n']} EX {100*e['ex']:.1f} exec {100*e['exec']:.1f} ctx {e['ctx_tokens_mean']:.0f}" +
          (f" cov {100*e['covering']:.1f} js {100*e['join_safe']:.1f} excov {100*e['ex_cov']:.1f}/{100*e['B0_on_cov']:.1f} noncov {100*e['ex_noncov']:.1f}/{100*e['B0_on_noncov']:.1f}" if "covering" in e else ""))
for k, v in res["paired"].items():
    print(f"  {k}: {100*v['delta']:+.1f} [{100*v['boot95'][0]:+.1f},{100*v['boot95'][1]:+.1f}] disc {[x for kk, x in v.items() if kk.endswith('_only')]} p={v['mcnemar_p']:.2g}")
