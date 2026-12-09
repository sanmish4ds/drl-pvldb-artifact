#!/usr/bin/env python3
"""Score k=10 suite results (B2, B2NH, B3) by replaying frozen batch results with the router cap set to 10.
  python scripts/score_k10.py --results r1.jsonl [repairs.jsonl] --out results/claude/k10/paired_pg"""
import argparse, json, shutil, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
import drl.routers as R  # noqa
import drl.runner as RUN  # noqa
from drl.backends import ReplayBackend  # noqa
from drl.suite import connector, load_questions, load_schemas  # noqa
_orig = R.build_contexts
RUN.build_contexts = lambda *a, **kw: _orig(*a, **{**kw, "k": 10})

ap = argparse.ArgumentParser(); ap.add_argument("--results", nargs="+", required=True)
ap.add_argument("--out", default="results/claude/k10/paired_pg"); a = ap.parse_args()
out = ROOT / a.out
if out.exists(): shutil.rmtree(out)
out.mkdir(parents=True)
be = ReplayBackend(a.results, pending_path=out / "pending_repairs_noprefix.jsonl", id_prefix="k10_")
conn = connector("postgres")
s = RUN.run_paired(load_questions("postgres"), load_schemas("postgres", conn), be, conn,
                   RUN.RunConfig(dialect="postgres", setups=("B2", "B2NH", "B3")), out)
p = out / "pending_repairs_noprefix.jsonl"
if p.exists():
    with open(out / "pending_repairs.jsonl", "w") as f:
        for l in open(p):
            d = json.loads(l); d["custom_id"] = "k10_" + d["custom_id"]; f.write(json.dumps(d) + "\n")
print(json.dumps({"pending_repairs": len(be.pending), "summary": {k: {"n": v["n"], "ex": round(v["ex"], 4),
      "outcomes": {o: c for o, c in v["outcomes"].items() if c}} for k, v in s.items()}}, indent=1))
