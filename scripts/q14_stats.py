#!/usr/bin/env python3
"""Paired stats for the local qwen2.5:14b-instruct runs (suite + BIRD dev), as in k10_stats. Writes results/q14/q14_stats.json."""
import json, os, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT / "scripts")); sys.path.insert(0, str(ROOT / "src"))
from paired_stats import wilson, mcnemar, boot  # noqa
from drl.routers import drl_route  # noqa
from router_recall import bird_items  # noqa
def ok(m): return {k: r["outcome"] == "delivered_correct" for k, r in m.items()}
def block(S, cov, pairs, extra=None):
    out = {"per_setup": {}, "paired": {}}
    for s, m in S.items():
        n = len(m); k = sum(ok(m).values())
        e = {"n": n, "ex": k / n, "wilson95": wilson(k, n),
             "exec": sum(r["outcome"] in ("delivered_correct", "delivered_incorrect") for r in m.values()) / n,
             "outcomes": {}}
        for r in m.values(): e["outcomes"][r["outcome"]] = e["outcomes"].get(r["outcome"], 0) + 1
        if s in cov:
            c = cov[s]; cv = [q for q in m if c.get(q)]; nc = [q for q in m if not c.get(q)]; b = ok(S["B0"])
            e.update(covering=len(cv) / n, ex_cov=sum(ok(m)[q] for q in cv) / max(1, len(cv)), B0_on_cov=sum(b[q] for q in cv) / max(1, len(cv)),
                     ex_noncov=sum(ok(m)[q] for q in nc) / max(1, len(nc)), B0_on_noncov=sum(b[q] for q in nc) / max(1, len(nc)))
        if "context_tokens_o200k" in next(iter(m.values())): e["ctx_tokens_mean"] = sum(r["context_tokens_o200k"] for r in m.values()) / n
        out["per_setup"][s] = e
    for a, b in pairs:
        A, B = ok(S[a]), ok(S[b]); x, y, p = mcnemar(A, B); ks = set(A) & set(B)
        out["paired"][f"{b} vs {a}"] = {"n": len(ks), "delta": (sum(B[k] for k in ks) - sum(A[k] for k in ks)) / len(ks),
                                       "boot95": boot(A, B, B=10000, seed=0), f"{a}_only": x, f"{b}_only": y, "mcnemar_p": p}
    return out
res = {"model": "qwen2.5:14b-instruct (Ollama digest 7cdf5a0187d5), temperature 0, seed 7, num_ctx 16384, MacBook Pro"}
S = {}
for l in open(ROOT / os.environ.get("Q14_SUITE", "results/q14/suite/records.jsonl")):
    r = json.loads(l); S.setdefault({"B2": "B2@10", "B2NH": "B2NH@10", "B3NH": "B3NH@10"}.get(r["setup"], r["setup"]), {})[r["qid"]] = r
cov = {s: {q: r["route"]["covering"] for q, r in m.items()} for s, m in S.items() if s != "B0"}
res["suite"] = block(S, cov, [("B0", "B2@10"), ("B0", "B2NH@10"), ("B0", "B3NH@10"), ("B2NH@10", "B3NH@10"), ("B2@10", "B2NH@10")])
m = S["B3NH@10"]; b2 = ok(S["B2NH@10"])
rej = [q for q, r in m.items() if r.get("initial_stage") == "rejected"]
rep = [q for q, r in m.items() if r.get("n_repairs")]
res["suite"]["b3nh_detail"] = {"first_attempt_stages": {s: sum(r.get("initial_stage") == s for r in m.values()) for s in {r.get("initial_stage") for r in m.values()}},
    "first_attempt_rejected": len(rej), "rejected_but_correct_in_B2NH": [(q, m[q]["attempts"][0]["reason"]) for q in rej if b2[q]],
    "repair_turns": len(rep), "repaired_now_correct": sum(ok(m)[q] for q in rep),
    "final_rejected": sum(r["outcome"] == "rejected" for r in m.values())}
B = {}
for l in open(ROOT / "results/q14/bird/records.jsonl"):
    r = json.loads(l)
    if r["outcome"] == "gold_error": continue
    B.setdefault({"B2": "B2@10"}.get(r["setup"], r["setup"]), {})[r["i"]] = r
items, _ = bird_items()
bc = {"B2@10": {i: it["gold"] <= set(drl_route(it["tables"], it["graph"], it["question"] + " " + (it.get("evidence") or ""), None, 10)) for i, it in enumerate(items)}}
res["bird"] = block(B, bc, [("B0", "B2@10")])
(ROOT / os.environ.get("Q14_OUT", "results/q14/q14_stats.json")).write_text(json.dumps(res, indent=1))
for w in ("suite", "bird"):
    print("==", w)
    for s, e in res[w]["per_setup"].items():
        print(f"{s:8s} EX {100*e['ex']:.1f} [{100*e['wilson95'][0]:.1f},{100*e['wilson95'][1]:.1f}] exec {100*e['exec']:.1f}",
              (f"cov {100*e['covering']:.1f} excov {100*e['ex_cov']:.1f}/{100*e['B0_on_cov']:.1f} noncov {100*e['ex_noncov']:.1f}/{100*e['B0_on_noncov']:.1f}" if "covering" in e else ""),
              f"ctx {e.get('ctx_tokens_mean', 0):.0f}")
    for k, v in res[w]["paired"].items():
        print(f"  {k}: {100*v['delta']:+.1f} [{100*v['boot95'][0]:+.1f},{100*v['boot95'][1]:+.1f}] disc {[x for kk, x in v.items() if kk.endswith('_only')]} p={v['mcnemar_p']:.2g}")
print(json.dumps(res["suite"]["b3nh_detail"], indent=1))
