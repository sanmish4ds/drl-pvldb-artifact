#!/usr/bin/env python3
"""Score the EX-vs-N run (qwen2.5:7b-instruct, Ollama, temperature 0, seed 7) on the box PostgreSQL. $0, no model calls.
Design (scripts/build_q7_scale_requests.py, results/q7/scale_manifest.json): 200 suite questions (rng 20261201, as in
scale_isolation.py), relevant subgraph (gold tables + shortest FK bridges, real names/columns) plus N synthetic distractor
relations, N in {0,50,100,200,400}, collide in {0, 0.2} (copies of relevant tables under colliding names), all relevant FK
edges visible, instance seed 0. B0 = whole synthetic catalog; B2NH = hint-free router, k=10. The real tables keep their names,
so generated SQL runs on the seeded PostgreSQL DB of the question's schema; a reference to a distractor fails as exec_error.
Scoring = the suite's: extract_sql -> read-only execution (5 s) -> ex_match with the gold top-k tie spec.
B0 prompts over the 14.5k-token budget were never sent (manifest over_context); they are counted as failures in 'ex_all'
and excluded from 'ex_sent'. Writes results/q7/scale/records.jsonl and results/q7/scale_ex.json (+ fig_scale_ex.pdf).
  python scripts/score_q7_scale.py results/q7/results_q7_scale.jsonl [--fig paper/fig_scale_ex.pdf]"""
import argparse, json, sys
from collections import defaultdict
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src")); sys.path.insert(0, str(ROOT / "scripts"))
from paired_stats import wilson, mcnemar, boot  # noqa: E402
from drl.admission import extract_sql  # noqa: E402
from drl.backends import AnthropicBatchBackend  # noqa: E402
from drl.diagnostics import ex_match, topk_tie_spec  # noqa: E402
from drl.runner import _run_sql  # noqa: E402
from drl.suite import connector, load_questions  # noqa: E402
ap = argparse.ArgumentParser(); ap.add_argument("results", nargs="+"); ap.add_argument("--out", default="results/q7")
ap.add_argument("--fig", default=None); a = ap.parse_args()
man = json.load(open(ROOT / "results/q7/scale_manifest.json"))
Q = {q.id: q for q in load_questions("postgres")}
store = {}
for fn in a.results:
    for l in open(fn):
        if l.strip(): d = json.loads(l); store[d["custom_id"]] = d
parser = AnthropicBatchBackend(); cf = connector("postgres"); conns, gold = {}, {}
def conn(s):
    if s not in conns: conns[s] = cf(s)
    return conns[s]
recs = []
for cid, m in sorted(man.items()):
    q = Q[m["qid"]]; c = conn(q.schema)
    if q.id not in gold:
        g, gerr = _run_sql(c, q.gold_sql, "postgres", 5000)
        spec = topk_tie_spec(q.gold_sql, lambda x, c=c: _run_sql(c, x, "postgres", 20000)[0], "postgres") if g is not None else None
        gold[q.id] = (g, gerr, spec)
    g, gerr, spec = gold[q.id]
    r = {"custom_id": cid, "qid": q.id, "schema": q.schema, "n": m["n"], "collide": m["collide"], "cond": m["cond"],
         "covering": m["covering"], "recall": m["recall"], "prompt_o200k": m["prompt_o200k"]}
    if m["over_context"]: r["outcome"] = "over_context"
    elif cid not in store: r["outcome"] = "missing"
    elif gerr: r["outcome"] = "gold_error"; r["error"] = gerr
    else:
        gr = parser.parse_result(store[cid]); r["backend_error"] = gr.error
        sql = extract_sql(gr.raw_text, "postgres", check_functions=False) if gr.raw_text else None
        r["pred_sql"] = sql
        if sql is None: r["outcome"] = "unparseable"
        else:
            rows, err = _run_sql(c, sql, "postgres", 5000); r["error"] = err
            r["outcome"] = "exec_error" if rows is None else ("delivered_correct" if ex_match(rows, g, spec) else "delivered_incorrect")
    recs.append(r)
out = ROOT / a.out; (out / "scale").mkdir(parents=True, exist_ok=True)
with open(out / "scale/records.jsonl", "w") as f:
    for r in recs: f.write(json.dumps(r, default=str) + "\n")
cells = defaultdict(dict)
for r in recs: cells[(r["n"], r["collide"], r["cond"])][r["qid"]] = r
ok = lambda m: {k: v["outcome"] == "delivered_correct" for k, v in m.items() if v["outcome"] not in ("gold_error", "missing")}
res = {"model": "qwen2.5:7b-instruct (Ollama digest 845dbda0ea48), temperature 0, seed 7, num_ctx 16384, MacBook Pro",
       "design": "200 questions; relevant subgraph + N distractors; collide 0/0.2; FK visible 1.0; instance seed 0; B0 = whole synthetic catalog, B2NH = hint-free router k=10",
       "missing": sum(r["outcome"] == "missing" for r in recs), "over_context": sum(r["outcome"] == "over_context" for r in recs),
       "gold_error_questions": sorted({r["qid"] for r in recs if r["outcome"] == "gold_error"}), "cells": {}, "paired": {}}
for (n, pc, cond), m in sorted(cells.items()):
    o = ok(m); sent = {k: v for k, v in o.items() if m[k]["outcome"] not in ("over_context", "missing")}
    k_all, n_all = sum(o.values()), max(1, len(o))
    oc = defaultdict(int)
    for v in m.values(): oc[v["outcome"]] += 1
    cov = [q for q in o if m[q]["covering"]]
    res["cells"][f"n={n}|collide={pc}|{cond}"] = {"n_questions": n_all, "ex_all": k_all / n_all, "wilson95": wilson(k_all, n_all),
        "n_sent": len(sent), "ex_sent": sum(sent.values()) / max(1, len(sent)), "outcomes": dict(oc),
        "covering": len(cov) / n_all, "ex_covering": sum(o[q] for q in cov) / max(1, len(cov)),
        "mean_prompt_o200k": sum(v["prompt_o200k"] for v in m.values()) / len(m)}
for (n, pc, cond), m in sorted(cells.items()):
    if cond != "B2NH": continue
    A, B = ok(cells[(n, pc, "B0")]), ok(m); ks = set(A) & set(B)
    if not ks: continue
    x, y, p = mcnemar(A, B)
    res["paired"][f"n={n}|collide={pc}|B2NH vs B0"] = {"n": len(ks), "delta": (sum(B[k] for k in ks) - sum(A[k] for k in ks)) / len(ks),
        "boot95": boot(A, B, B=10000, seed=0), "B0_only": x, "B2NH_only": y, "mcnemar_p": p}
for cond in ("B0", "B2NH"):
    for (n, pc, c2), m in sorted(cells.items()):
        if c2 != cond or n == 0: continue
        A, B = ok(cells[(0, 0.0, cond)]), ok(m); ks = set(A) & set(B)
        if not ks: continue
        x, y, p = mcnemar(A, B)
        res["paired"][f"{cond} n={n}|collide={pc} vs n=0"] = {"n": len(ks), "delta": (sum(B[k] for k in ks) - sum(A[k] for k in ks)) / len(ks),
            "boot95": boot(A, B, B=10000, seed=0), "n0_only": x, "nN_only": y, "mcnemar_p": p}
(out / "scale_ex.json").write_text(json.dumps(res, indent=1))
print("missing", res["missing"], "over_context", res["over_context"], "gold_error_q", len(res["gold_error_questions"]))
for k, e in res["cells"].items():
    if not e["n_sent"]: continue
    print(f"{k:28s} EX {100*e['ex_all']:.1f} [{100*e['wilson95'][0]:.1f},{100*e['wilson95'][1]:.1f}] sent {e['n_sent']} cov {100*e['covering']:.1f} tok {e['mean_prompt_o200k']:.0f} {e['outcomes']}")
for k, v in res["paired"].items():
    print(f"  {k}: {100*v['delta']:+.1f} [{100*v['boot95'][0]:+.1f},{100*v['boot95'][1]:+.1f}] p={v['mcnemar_p']:.2g}")
if a.fig:
    import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
    fig, axs = plt.subplots(1, 2, figsize=(3.4, 1.7), sharey=True)
    for ax, pc in zip(axs, (0.0, 0.2)):
        for cond, mk, lab in (("B0", "s", "full catalog"), ("B2NH", "o", "router (hint-free, k=10)")):
            ns = [n for n in (0, 50, 100, 200, 400) if f"n={n if pc == 0 or n else 0}|collide={pc if n else 0.0}|{cond}" in res["cells"]]
            ns = [n for n in ns if res["cells"][f"n={n}|collide={pc if n else 0.0}|{cond}"]["n_sent"]]
            ks = [f"n={n}|collide={pc if n else 0.0}|{cond}" for n in ns]
            y = [100 * res["cells"][k]["ex_all"] for k in ks]
            lo = [100 * (res["cells"][k]["ex_all"] - res["cells"][k]["wilson95"][0]) for k in ks]
            hi = [100 * (res["cells"][k]["wilson95"][1] - res["cells"][k]["ex_all"]) for k in ks]
            ax.errorbar(ns, y, yerr=[lo, hi], marker=mk, ms=3, lw=1, capsize=2, label=lab)
        ax.set_title(f"{int(pc*100)}% collisions", fontsize=7); ax.set_xlabel("added relations $N$", fontsize=7); ax.tick_params(labelsize=6)
    axs[0].set_ylabel("EX (%)", fontsize=7); axs[0].legend(fontsize=5.5, loc="lower left")
    fig.tight_layout(pad=0.3); fig.savefig(ROOT / a.fig)
