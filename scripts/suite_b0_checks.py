#!/usr/bin/env python3
"""B0+checks on the 1,000-question suite (paper Table 1 top, Table 5, Table 11, Section 3.7).

NOT YET RUN IN THIS ARTIFACT. The paper replays saved B0 responses through
admission and gives each rejected or failed answer the same single repair turn.

This script lists B0 records whose first attempt did not deliver a correct or
incorrect execution (exec_error / unparseable / rejected) and writes repair
request stubs. It does not invent repaired answers or EX numbers.

  python3 scripts/suite_b0_checks.py --records results/claude/paired_pg_final/records.jsonl --out /tmp/b0_checks_claude.jsonl
"""
import argparse
import json
from pathlib import Path

FAIL = {"exec_error", "unparseable", "rejected", "no_sql_or_rejected"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--records", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    n = fail = 0
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    with open(a.out, "w") as out:
        for line in open(a.records):
            r = json.loads(line)
            if r.get("setup") != "B0":
                continue
            n += 1
            if r.get("outcome") in FAIL or r.get("error"):
                fail += 1
                out.write(json.dumps({
                    "qid": r["qid"],
                    "setup": "B0CHECKS",
                    "first_outcome": r.get("outcome"),
                    "reason": r.get("error") or r.get("outcome"),
                    "status": "NOT YET RUN",
                }) + "\n")
    print(f"B0 records {n}; first-attempt failures needing a repair turn: {fail}")
    print("NOT YET RUN: send repair requests, rescore, and freeze under results/.")


if __name__ == "__main__":
    main()
