#!/usr/bin/env python3
"""Paired stats for hint-free B3@10 vs B0, B2NH@10, B3@10 (hint-boosted). Writes results/claude/k10/b3nh_stats.json."""
import json, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT / "scripts"))
from paired_stats import wilson, mcnemar, boot  # noqa
def load(p):
    d = {}
    for l in open(ROOT / p):
        r = json.loads(l); d.setdefault(r["setup"], {})[r["qid"]] = r
    return d
base = load("results/claude/paired_pg_final/records.jsonl"); k10 = load("results/claude/k10/paired_pg/records.jsonl")
nh = load("results/claude/k10/b3nh_pg/records.jsonl")
S = {"B0": base["B0"], "B2NH@10": k10["B2NH"], "B3@10": k10["B3"], "B3NH@10": nh["B3"], "B2NH@10(replay)": nh["B2"], "ORACLE": base["ORACLE"]}
ok = {s: {q: r["outcome"] == "delivered_correct" for q, r in m.items()} for s, m in S.items()}
assert ok["B2NH@10"] == ok["B2NH@10(replay)"]
out = {"per_setup": {}, "paired": {}}
m = S["B3NH@10"]; n = len(m); k = sum(ok["B3NH@10"].values())
rej = [q for q, r in m.items() if r.get("initial_stage") == "rejected"]
first = {}
for r in m.values(): first[r.get("initial_stage")] = first.get(r.get("initial_stage"), 0) + 1
rep = [q for q, r in m.items() if r.get("repaired") or r.get("n_repairs")]
cov = [q for q, r in m.items() if r["route"]["covering"]]
out["per_setup"]["B3NH@10"] = {"n": n, "ex": k / n, "wilson95": wilson(k, n),
    "exec": sum(r["outcome"] in ("delivered_correct", "delivered_incorrect") for r in m.values()) / n,
    "outcomes": {o: sum(r["outcome"] == o for r in m.values()) for o in {r["outcome"] for r in m.values()}},
    "first_attempt_stages": first, "first_attempt_rejected": rej,
    "rejected_were_correct_in_B2NH@10": [q for q in rej if ok["B2NH@10"][q]],
    "repair_turns": len(rep), "repaired_now_correct": sum(ok["B3NH@10"][q] for q in rep),
    "covering": len(cov) / n, "ex_cov": sum(ok["B3NH@10"][q] for q in cov) / len(cov),
    "ex_noncov": sum(ok["B3NH@10"][q] for q in m if q not in cov) / (n - len(cov)),
    "ctx_tokens_mean": sum(r["context_tokens_o200k"] for r in m.values()) / n,
    "join_safe": sum(r["route"]["join_safe"] for r in m.values()) / n,
    "input_tokens_api_total": sum(r["input_tokens_api"] for r in m.values()),
    "input_tokens_api_B2NH@10": sum(r["input_tokens_api"] for r in S["B2NH@10"].values())}
for a in ("B0", "B2NH@10", "B3@10", "ORACLE"):
    A, B = ok[a], ok["B3NH@10"]; x, y, p = mcnemar(A, B)
    out["paired"][f"B3NH@10 vs {a}"] = {"delta": (sum(B.values()) - sum(A.values())) / len(A), "boot95": boot(A, B, B=10000, seed=0),
                                         f"{a}_only": x, "B3NH@10_only": y, "mcnemar_p": p}
(ROOT / "results/claude/k10/b3nh_stats.json").write_text(json.dumps(out, indent=1))
print(json.dumps(out, indent=1))
