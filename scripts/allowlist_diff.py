#!/usr/bin/env python3
"""Compare B3-family records before/after the allowlist normalization fix (Nov 21, 2026)."""
import json, sys
def load(p, setup):
    d = {}
    for l in open(p):
        r = json.loads(l)
        if r["setup"] == setup: d[r["qid"]] = r
    return d
def fa(r):
    a = (r.get("attempts") or [{}])[0]
    return r.get("initial_stage"), a.get("reason")
old, new, setup = sys.argv[1], sys.argv[2], sys.argv[3]
O, N = load(old, setup), load(new, setup)
assert set(O) == set(N), "qid sets differ"
ch = [q for q in O if fa(O[q]) != fa(N[q]) or O[q]["outcome"] != N[q]["outcome"] or O[q]["pred_sql"] != N[q]["pred_sql"]]
rej_o = [q for q in O if fa(O[q])[0] == "rejected"]; rej_n = [q for q in N if fa(N[q])[0] == "rejected"]
print(json.dumps({"setup": setup, "n": len(O), "has_initial_stage": any("initial_stage" in r for r in O.values()),
  "first_attempt_rejected_before": len(rej_o), "after": len(rej_n),
  "ex_before": sum(r["outcome"] == "delivered_correct" for r in O.values()), "ex_after": sum(r["outcome"] == "delivered_correct" for r in N.values()),
  "repairs_before": sum(bool(r.get("n_repairs")) for r in O.values()), "repairs_after": sum(bool(r.get("n_repairs")) for r in N.values()),
  "changed": [{"qid": q, "before": [*fa(O[q]), O[q]["outcome"], O[q].get("n_repairs")], "after": [*fa(N[q]), N[q]["outcome"], N[q].get("n_repairs")]} for q in ch],
  "rejected_after_reasons": {q: fa(N[q])[1] for q in rej_n}}, indent=1))
