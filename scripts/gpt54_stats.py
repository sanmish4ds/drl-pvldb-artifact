#!/usr/bin/env python3
"""Paired stats for gpt-5.4 vs full catalog (B0), B2NH@10 -> B3NH@10 (admission+repair), oracle, and vs claude-sonnet-5-5
on the same questions. Same helpers as the Sonnet stats (Wilson, exact McNemar, paired bootstrap, B=10000, seed 0).
Questions whose gold fails to execute in either run are dropped from every comparison (count reported).
  python scripts/gpt54_stats.py   -> results/gpt54/gpt54_stats.json"""
import json, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT / "scripts"))
from paired_stats import wilson, mcnemar, boot  # noqa
def load(p):
    d = {}
    for l in open(ROOT / p):
        r = json.loads(l); d.setdefault(r["setup"], {})[r["qid"]] = r
    return d
G0 = load("results/gpt54/paired_pg/records.jsonl"); GNH = load("results/gpt54/b3nh_pg/records.jsonl")
S0 = load("results/claude/paired_pg_final/records.jsonl"); SNH = load("results/claude/k10/b3nh_pg/records.jsonl")
G = {"B0": G0["B0"], "B2NH@10": GNH["B2"], "B3NH@10": GNH["B3"], "ORACLE": G0["ORACLE"]}
S = {"B0": S0["B0"], "B2NH@10": SNH["B2"], "B3NH@10": SNH["B3"], "ORACLE": S0["ORACLE"]}
bad = {q for M in (G, S) for m in M.values() for q, r in m.items() if r["outcome"] == "gold_error"}
qids = sorted(set(G["B0"]) & set(S["B0"]) - bad)
ok = lambda M: {s: {q: M[s][q]["outcome"] == "delivered_correct" for q in qids} for s in M}
g, s = ok(G), ok(S)
n = len(qids); out = {"n": n, "dropped_gold_error": sorted(bad), "per_setup": {}, "paired_gpt54": {}, "paired_sonnet": {}, "gpt54_vs_sonnet": {}}
for name, M, o in (("gpt-5.4", G, g), ("claude-sonnet-5-5", S, s)):
    for st in M:
        k = sum(o[st].values()); recs = [M[st][q] for q in qids]
        d = {"n": n, "ex": k / n, "wilson95": wilson(k, n),
             "exec": sum(r["outcome"] in ("delivered_correct", "delivered_incorrect") for r in recs) / n,
             "outcomes": {x: sum(r["outcome"] == x for r in recs) for x in sorted({r["outcome"] for r in recs})},
             "ctx_tokens_mean": sum(r["context_tokens_o200k"] for r in recs) / n,
             "covering": sum(r["route"]["covering"] for r in recs) / n}
        if st == "B3NH@10":
            d["repair_turns"] = sum(1 for r in recs if r.get("repaired") or r.get("n_repairs"))
            d["repaired_now_correct"] = sum(o[st][r["qid"]] for r in recs if r.get("repaired") or r.get("n_repairs"))
            d["rejected_that_were_correct_in_B2NH@10"] = sum(1 for r in recs if r.get("initial_stage") == "rejected" and o["B2NH@10"][r["qid"]])
        out["per_setup"][f"{name}|{st}"] = d
def cmp(o, a, b):
    x, y, p = mcnemar(o[a], o[b])
    return {"delta": (sum(o[b].values()) - sum(o[a].values())) / n, "boot95": boot(o[a], o[b], B=10000, seed=0),
            f"{a}_only": x, f"{b}_only": y, "mcnemar_p": p}
for tag, o, dst in (("gpt", g, "paired_gpt54"), ("sonnet", s, "paired_sonnet")):
    for a, b in (("B0", "B2NH@10"), ("B0", "B3NH@10"), ("B2NH@10", "B3NH@10"), ("B0", "ORACLE")):
        out[dst][f"{b} vs {a}"] = cmp(o, a, b)
for st in g:
    A, B = s[st], g[st]; x, y, p = mcnemar(A, B)
    out["gpt54_vs_sonnet"][st] = {"delta_gpt_minus_sonnet": (sum(B.values()) - sum(A.values())) / n, "boot95": boot(A, B, B=10000, seed=0),
                                  "sonnet_only": x, "gpt_only": y, "mcnemar_p": p}
(ROOT / "results/gpt54/gpt54_stats.json").write_text(json.dumps(out, indent=1)); print(json.dumps(out, indent=1))
