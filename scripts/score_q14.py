#!/usr/bin/env python3
"""Score local-model (Ollama) results for the suite by replay on the box PG17, router cap k=10.
Pass 1: B0, B2 (hint-boosted @10), B2NH (hint-free @10).  Pass 2: hint-free B3 @10 (first attempt = B2NH response,
admission -> RAST typing -> NULL policy -> plan gate advisory -> execution; one repair turn).
Pending repair requests (ids <tag>nh_<qid>__B3__r1) are written to <out>/pending_repairs.jsonl for the local runner.
  python scripts/score_q14.py --results r.jsonl [repairs.jsonl] --tag q14 --out results/q14/suite [--only-present]"""
import argparse, json, shutil, sys, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import drl.routers as R  # noqa
import drl.runner as RUN  # noqa
from drl.backends import ReplayBackend  # noqa
from drl.suite import connector, load_questions, load_schemas  # noqa
_orig = R.build_contexts
ap = argparse.ArgumentParser(); ap.add_argument("--results", nargs="+", required=True); ap.add_argument("--tag", default="q14")
ap.add_argument("--out", default="results/q14/suite"); ap.add_argument("--only-present", action="store_true"); a = ap.parse_args()
P, PNH = a.tag + "_", a.tag + "nh_"
store = {}
for fn in a.results:
    for l in open(fn):
        if l.strip():
            d = json.loads(l); store[d["custom_id"]] = d
qs = load_questions("postgres")
if a.only_present:
    present = {c[len(P):].rsplit("__", 1)[0] for c in store if c.startswith(P)}
    qs = [q for q in qs if q.id in present]
out = ROOT / a.out
if out.exists(): shutil.rmtree(out)
out.mkdir(parents=True)
conn = connector("postgres"); sch = load_schemas("postgres", conn)
tmp = Path(tempfile.mkdtemp())
# pass 1
RUN.build_contexts = lambda *x, **kw: _orig(*x, **{**kw, "k": 10})
f1 = tmp / "p1.jsonl"; f1.write_text("".join(json.dumps(d) + "\n" for c, d in store.items() if c.startswith(P)))
be1 = ReplayBackend([f1], pending_path=None, id_prefix=P, model=a.tag)
s1 = RUN.run_paired(qs, sch, be1, conn, RUN.RunConfig(dialect="postgres", setups=("B0", "B2", "B2NH")), out / "p1")
# pass 2: hint-free B3
def patched(*x, **kw):
    c = _orig(*x, **{**kw, "k": 10}); c["B2"] = c["B3"] = c["B2NH"]; return c
RUN.build_contexts = patched
f2 = tmp / "p2.jsonl"
with open(f2, "w") as f:
    for c, d in store.items():
        if c.startswith(P) and c.endswith("__B2NH"):
            d2 = dict(d); d2["custom_id"] = PNH + c[len(P):-len("__B2NH")] + "__B2"; f.write(json.dumps(d2) + "\n")
        elif c.startswith(PNH):
            f.write(json.dumps(d) + "\n")
be2 = ReplayBackend([f2], pending_path=tmp / "pend.jsonl", id_prefix=PNH, model=a.tag)
s2 = RUN.run_paired(qs, sch, be2, conn, RUN.RunConfig(dialect="postgres", setups=("B2", "B3")), out / "p2")
if (tmp / "pend.jsonl").exists():
    with open(out / "pending_repairs.jsonl", "w") as f:
        for l in open(tmp / "pend.jsonl"):
            d = json.loads(l); p = d["params"]
            f.write(json.dumps({"custom_id": PNH + d["custom_id"], "params": {"system": p["system"], "messages": p["messages"], "max_tokens": p["max_tokens"]}}) + "\n")
recs = [json.loads(l) for l in open(out / "p1/records.jsonl")]
for l in open(out / "p2/records.jsonl"):
    r = json.loads(l)
    if r["setup"] == "B3": r["setup"] = "B3NH"; recs.append(r)
with open(out / "records.jsonl", "w") as f:
    for r in recs:
        if r.get("backend_error") == "pending" or r.get("outcome") is None: continue
        f.write(json.dumps(r) + "\n")
summ = {}
for r in recs:
    if r.get("outcome") is None: continue
    s = summ.setdefault(r["setup"], {"n": 0, "correct": 0, "outcomes": {}})
    s["n"] += 1; s["correct"] += r["outcome"] == "delivered_correct"; s["outcomes"][r["outcome"]] = s["outcomes"].get(r["outcome"], 0) + 1
for s in summ.values(): s["ex"] = s["correct"] / s["n"]
(out / "summary.json").write_text(json.dumps(summ, indent=1))
print(json.dumps({"pending_repairs": len(be2.pending), "summary": summ}, indent=1))
