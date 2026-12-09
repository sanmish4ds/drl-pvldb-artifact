#!/usr/bin/env python3
"""Paired stats for router cap k=10 vs B0 and vs k=5 (suite + BIRD dev). Writes results/claude/k10/k10_stats.json."""
import json, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src")); sys.path.insert(0, str(ROOT / "scripts"))
from paired_stats import wilson, mcnemar, boot  # noqa
from drl.routers import drl_route, ntok  # noqa
from drl.context import serialize_context  # noqa
from router_recall import bird_items  # noqa

def load(p, key, rename=None):
    d = {}
    for l in open(ROOT / p):
        r = json.loads(l)
        if r["outcome"] == "gold_error": continue
        s = (rename or {}).get(r["setup"], r["setup"])
        d.setdefault(s, {})[r[key]] = r
    return d

def ok(m): return {k: r["outcome"] == "delivered_correct" for k, r in m.items()}

def block(S, cov, ctx, pairs):
    out = {"per_setup": {}, "paired": {}}
    for s, m in S.items():
        n = len(m); k = sum(ok(m).values())
        e = {"n": n, "ex": k / n, "wilson95": wilson(k, n), "exec": sum(r["outcome"] in ("delivered_correct", "delivered_incorrect") for r in m.values()) / n,
             "outcomes": {}}
        for r in m.values(): e["outcomes"][r["outcome"]] = e["outcomes"].get(r["outcome"], 0) + 1
        if s in cov:
            c = cov[s]; cv = [q for q in m if c.get(q)]; nc = [q for q in m if not c.get(q)]
            e.update(covering=len(cv) / n, n_cov=len(cv),
                     ex_cov=sum(ok(m)[q] for q in cv) / max(1, len(cv)), ex_noncov=sum(ok(m)[q] for q in nc) / max(1, len(nc)))
            if "B0" in S:
                b = ok(S["B0"]); e["B0_on_cov"] = sum(b[q] for q in cv) / max(1, len(cv)); e["B0_on_noncov"] = sum(b[q] for q in nc) / max(1, len(nc))
        if s in ctx: e["ctx_tokens_mean"] = sum(ctx[s][q] for q in m) / n
        out["per_setup"][s] = e
    for a, b in pairs:
        A, B = ok(S[a]), ok(S[b]); x, y, p = mcnemar(A, B)
        ks = set(A) & set(B)
        out["paired"][f"{b} vs {a}"] = {"n": len(ks), "delta": (sum(B[k] for k in ks) - sum(A[k] for k in ks)) / len(ks),
                                       "boot95": boot(A, B, B=10000, seed=0), f"{a}_only": x, f"{b}_only": y, "mcnemar_p": p}
    return out

res = {}
# ---------------- suite
S = load("results/claude/paired_pg_final/records.jsonl", "qid")
S = {s: S[s] for s in ("B0", "B2", "B2NH", "B3", "ORACLE")}
K = load("results/claude/k10/paired_pg/records.jsonl", "qid", {"B2": "B2@10", "B2NH": "B2NH@10", "B3": "B3@10"})
S.update(K)
cov = {s: {q: r["route"]["covering"] for q, r in m.items()} for s, m in S.items()}
ctx = {s: {q: r["context_tokens_o200k"] for q, r in m.items()} for s, m in S.items()}
res["suite"] = block(S, cov, ctx, [("B0", "B2@10"), ("B0", "B2NH@10"), ("B0", "B3@10"), ("B2", "B2@10"), ("B2NH", "B2NH@10"),
                                   ("B3", "B3@10"), ("B2@10", "B3@10"), ("B2NH@10", "B3@10"), ("B2NH@10", "ORACLE")])
# ---------------- BIRD
B = load("results/claude/bird/records.jsonl", "i")
Bk = load("results/claude/k10/bird/records.jsonl", "i", {"B2": "B2@10"})
B.update(Bk)
items, _ = bird_items()
bc, bt = {"B2": {}, "B2@10": {}}, {"B2": {}, "B2@10": {}, "B0": {}}
for i, it in enumerate(items):
    T, G = it["tables"], it["graph"]
    bt["B0"][i] = ntok(serialize_context(T))
    for s, k in (("B2", 5), ("B2@10", 10)):
        sel = drl_route(T, G, it["question"] + " " + (it.get("evidence") or ""), None, k)
        bc[s][i] = it["gold"] <= set(sel); bt[s][i] = ntok(serialize_context({t: T[t] for t in sel}))
res["bird"] = block(B, bc, bt, [("B0", "B2@10"), ("B2", "B2@10"), ("B2@10", "ORACLE")])
(ROOT / "results/claude/k10/k10_stats.json").write_text(json.dumps(res, indent=1))
for w in res:
    print("==", w)
    for s, e in res[w]["per_setup"].items():
        print(f"{s:8s} EX {100*e['ex']:.1f} [{100*e['wilson95'][0]:.1f},{100*e['wilson95'][1]:.1f}] exec {100*e['exec']:.1f}",
              *(f"cov {100*e['covering']:.1f} excov {100*e['ex_cov']:.1f}/{100*e.get('B0_on_cov',0):.1f} exnon {100*e['ex_noncov']:.1f}/{100*e.get('B0_on_noncov',0):.1f}" for _ in [0] if 'covering' in e),
              f"ctx {e.get('ctx_tokens_mean',0):.0f}")
    for k, v in res[w]["paired"].items():
        print(f"  {k}: {100*v['delta']:+.1f} [{100*v['boot95'][0]:+.1f},{100*v['boot95'][1]:+.1f}] disc {[x for kk,x in v.items() if kk.endswith('_only')]} p={v['mcnemar_p']:.2g}")
