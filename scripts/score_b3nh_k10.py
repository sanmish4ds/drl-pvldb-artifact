#!/usr/bin/env python3
"""Hint-free B3 at k=10 on the suite: replay the frozen B2NH@10 responses as B3's first attempt
(admission -> RAST typing -> NULL policy -> plan gate advisory -> read-only execution), same code path as B3.
Implementation: contexts are patched so B2 == B3 == B2NH (hint-free, k=10); B2NH@10 batch results are re-keyed
k10nh_<qid>__B2 so the replayed 'B2' is exactly the B2NH@10 response. Repair turns use ids k10nh_<qid>__B3__r1.
  python scripts/score_b3nh_k10.py --results <k10 pilot> <k10 main> [repairs] --out results/claude/k10/b3nh_pg"""
import argparse, json, shutil, sys, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import drl.routers as R  # noqa
import drl.runner as RUN  # noqa
from drl.backends import ReplayBackend  # noqa
from drl.suite import connector, load_questions, load_schemas  # noqa
_orig = R.build_contexts
def patched(*a, **kw):
    c = _orig(*a, **{**kw, "k": 10}); c["B2"] = c["B3"] = c["B2NH"]; return c
RUN.build_contexts = patched
ap = argparse.ArgumentParser(); ap.add_argument("--results", nargs="+", required=True)
ap.add_argument("--out", default="results/claude/k10/b3nh_pg"); a = ap.parse_args()
tmp = Path(tempfile.mkdtemp()) / "rekeyed.jsonl"
with open(tmp, "w") as f:
    for fn in a.results:
        for l in open(fn):
            d = json.loads(l); c = d["custom_id"]
            if c.startswith("k10_") and c.endswith("__B2NH"):
                d["custom_id"] = "k10nh_" + c[4:-len("__B2NH")] + "__B2"; f.write(json.dumps(d) + "\n")
            elif c.startswith("k10nh_"):
                f.write(json.dumps(d) + "\n")
out = ROOT / a.out
if out.exists(): shutil.rmtree(out)
out.mkdir(parents=True)
be = ReplayBackend([tmp], pending_path=out / "pending_noprefix.jsonl", id_prefix="k10nh_")
conn = connector("postgres")
s = RUN.run_paired(load_questions("postgres"), load_schemas("postgres", conn), be, conn,
                   RUN.RunConfig(dialect="postgres", setups=("B2", "B3")), out)
p = out / "pending_noprefix.jsonl"
if p.exists():
    with open(out / "pending_repairs.jsonl", "w") as f:
        for l in open(p):
            d = json.loads(l); d["custom_id"] = "k10nh_" + d["custom_id"]; f.write(json.dumps(d) + "\n")
print(json.dumps({"pending_repairs": len(be.pending), "summary": {k: {"n": v["n"], "ex": round(v["ex"], 4),
      "outcomes": {o: c for o, c in v["outcomes"].items() if c}} for k, v in s.items()}}, indent=1))
