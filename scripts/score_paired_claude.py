#!/usr/bin/env python3
"""Score frozen claude-sonnet-5-5 batch results for the paired suite on the box PG17 (or MariaDB stand-in).
B3 repair turns not yet in the result files are written to <out>/pending_repairs.jsonl (batch format);
submit those, add the results file, and re-run: everything else replays deterministically.
  python scripts/score_paired_claude.py --results r1.jsonl [r2.jsonl ...] [--prefix pilot_] [--ids-from r1.jsonl]"""
import argparse
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from drl.backends import ReplayBackend  # noqa: E402
from drl.runner import RunConfig, run_paired  # noqa: E402
from drl.suite import connector, load_questions, load_schemas  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--results", nargs="+", required=True)
    ap.add_argument("--prefix", default="")
    ap.add_argument("--dialect", default="postgres")
    ap.add_argument("--out", default="results/claude/paired_pg")
    ap.add_argument("--setups", nargs="+", default=["B0", "B1", "LEX", "B2", "B2NH", "ORACLE", "B3"])
    ap.add_argument("--only-present", action="store_true", help="restrict to (question, setup) pairs present (pilot)")
    a = ap.parse_args()
    out = ROOT / a.out
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    be = ReplayBackend(a.results, pending_path=out / "pending_repairs.jsonl", id_prefix=a.prefix)
    qs = load_questions(a.dialect)
    setups = tuple(a.setups)
    if a.only_present:
        present = {k[len(a.prefix):] for k in be.store}
        qids = {k.split("__")[0] for k in present}
        qs = [q for q in qs if q.id in qids]
    conn = connector(a.dialect)
    s = run_paired(qs, load_schemas(a.dialect, conn), be, conn, RunConfig(dialect=a.dialect, setups=setups), out)
    if a.only_present:  # drop records for setups that were not requested in the pilot
        recs = [json.loads(l) for l in open(out / "records.jsonl")]
        keep = [r for r in recs if f"{r['qid']}__{r['setup']}" in present]
        with open(out / "records.jsonl", "w") as f:
            for r in keep:
                f.write(json.dumps(r) + "\n")
    print(json.dumps({"pending_repairs": len(be.pending), "summary": {k: {"n": v["n"], "ex": round(v["ex"], 4),
          "outcomes": {o: c for o, c in v["outcomes"].items() if c}} for k, v in s.items()}}, indent=1))


if __name__ == "__main__":
    main()
