#!/usr/bin/env python3
"""Offline recomputation of the database-selection columns of Table 9 (Dec 25, 2026 paper).

Recomputes right-database rates and mean table counts from public BIRD dev metadata,
the bundled catalog and frozen BGE-M3 embeddings. No model calls.
This is a recomputation, not the original raw output. Execution accuracy still
requires the missing model responses.
Run from the repository root: python3 scripts/dbfirst_offline.py
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "src"))

import bird_xl_followup as F
from drl.routers import BM25Tables

PAPER = {
    "DBDENSE": {"right_db_pct": 66.8, "mean_tables": 7.4},
    "DBKW": {"right_db_pct": 55.4, "mean_tables": 6.8},
    "DBGOLD": {"right_db_pct": 100.0, "mean_tables": 7.2},
}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default=str(ROOT / "results" / "dbfirst_offline.json"))
    args = ap.parse_args()
    T, G, origin = F.load_catalog()
    names = list(T)
    E, M = F.load_embeddings(names)
    bm = BM25Tables(T)
    qs = F.sample_questions()
    db_tables = {}
    for n in names:
        db_tables.setdefault(F.db_of(n), []).append(n)

    records = []
    for q in qs:
        dense = F.pick_db_dense(F.dense_rank(names, M, E, q["i"]))
        keyword = F.pick_db_keyword(bm.rank(F.question_text(q)))
        gold = q["db"]
        row = {"i": q["i"], "gold_db": gold, "picks": {}}
        for cond, db in (("DBDENSE", dense), ("DBKW", keyword), ("DBGOLD", gold)):
            row["picks"][cond] = {
                "db": db,
                "right_db": db == gold,
                "n_tables": len(db_tables.get(db, [])),
            }
        records.append(row)

    summary = {}
    for cond, paper in PAPER.items():
        vals = [r["picks"][cond] for r in records]
        right = sum(v["right_db"] for v in vals)
        pct = 100 * right / len(vals)
        mean = sum(v["n_tables"] for v in vals) / len(vals)
        summary[cond] = {
            "n": len(vals),
            "right_db_count": right,
            "right_db_pct": pct,
            "mean_tables": mean,
            "paper": paper,
            "matches_paper": f"{pct:.1f}" == f"{paper['right_db_pct']:.1f}"
            and f"{mean:.1f}" == f"{paper['mean_tables']:.1f}",
        }
    out = {
        "provenance": "Offline recomputation from public metadata and frozen embeddings; not original model outputs.",
        "summary": summary,
        "records": records,
    }
    p = Path(args.out)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(out, indent=2) + "\n")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
