#!/usr/bin/env python3
"""Offline replay of recovered B0+checks responses. No model calls.

Reads frozen responses from results/b0_checks/raw/ and writes a fresh
replay under --out (default: results/b0_checks/replay_out). The recovered
scored/ tree is left unchanged.

Needs the suite PostgreSQL databases, for example from
scripts/setup_scratch_pg.sh (port 5439).

  PGPORT=5439 python3 scripts/replay_b0_checks.py
  PGPORT=5439 python3 scripts/replay_b0_checks.py --limit 5
"""
import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "results/b0_checks"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", default=str(ROOT), help="drl-pvldb-artifact checkout (default: this repository)")
    ap.add_argument("--data", default=None, help="recovered B0+checks directory (default: <repo>/results/b0_checks)")
    ap.add_argument("--out", default=None, help="replay output directory (default: <data>/replay_out)")
    ap.add_argument("--limit", type=int)
    a = ap.parse_args()
    repo = Path(a.repo).resolve()
    data = Path(a.data).resolve() if a.data else repo / "results/b0_checks"
    out_root = Path(a.out).resolve() if a.out else data / "replay_out"
    sys.path.insert(0, str(repo / "src"))
    sys.dont_write_bytecode = True
    import drl.runner as RUN
    from drl.backends import ReplayBackend
    from drl.suite import connector, load_questions, load_schemas

    orig = RUN.build_contexts

    def patched(*args, **kw):
        c = orig(*args, **kw)
        c["B2"] = c["B3"] = c["B0"]
        return c

    RUN.build_contexts = patched
    os.environ.setdefault("PGPORT", "5439")
    conn = connector("postgres")
    qs = load_questions("postgres")
    if a.limit:
        qs = qs[: a.limit]
    schemas = load_schemas("postgres", conn)
    results = {}
    for m, prefix, expected in [
        ("claude", "b0r_", 55.3),
        ("gpt54", "g54b0r_", 54.9),
        ("q14", "q14b0r_", 48.2),
        ("q7", "q7b0r_", 48.4),
    ]:
        out = out_root / ("test" if a.limit else "scored") / m
        out.mkdir(parents=True, exist_ok=True)
        be = ReplayBackend([data / "raw" / f"{m}.jsonl"], pending_path=out / "pending.jsonl", id_prefix=prefix)
        s = RUN.run_paired(qs, schemas, be, conn, RUN.RunConfig(dialect="postgres", setups=("B2", "B3")), out)
        results[m] = {
            "pending": len(be.pending),
            "B0_ex": round(100 * s["B2"]["ex"], 2),
            "B0_checks_ex": round(100 * s["B3"]["ex"], 2),
            "paper_B0_checks_ex": expected,
            "n": s["B3"]["n"],
            "repaired": s["B3"]["repaired"],
        }
        print(m, json.dumps(results[m]), flush=True)
    if not a.limit:
        out_root.mkdir(parents=True, exist_ok=True)
        (out_root / "summary.json").write_text(json.dumps(results, indent=2) + "\n")
        print("wrote", out_root / "summary.json")


if __name__ == "__main__":
    main()
