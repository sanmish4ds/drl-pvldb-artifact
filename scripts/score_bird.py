#!/usr/bin/env python3
"""Score frozen claude-sonnet-5-5 BIRD-dev batch results (B0/B2/ORACLE) on the official SQLite DBs.
EX = BIRD official set equality (also bag equality reported). Read-only (mode=ro URI), 30 s limit.
  python scripts/score_bird.py <results.jsonl>... [--prefix pilot_] [--out results/claude/bird]"""
import argparse
import json
import sqlite3
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from drl.admission import extract_sql  # noqa: E402
from drl.backends import AnthropicBatchBackend  # noqa: E402

DB = ROOT / "data/bird/dev_20240627/dev_databases"


def run(db, sql, limit_s=30):
    con = sqlite3.connect(f"file:{DB / db / (db + '.sqlite')}?mode=ro", uri=True)
    t0 = time.monotonic()
    con.set_progress_handler(lambda: 1 if time.monotonic() - t0 > limit_s else 0, 10000)
    try:
        return con.execute(sql).fetchall(), None
    except Exception as e:  # noqa: BLE001
        return None, f"{type(e).__name__}: {e}"
    finally:
        con.close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("results", nargs="+")
    ap.add_argument("--prefix", default="")
    ap.add_argument("--out", default="results/claude/bird")
    a = ap.parse_args()
    dev = json.load(open(ROOT / "_import/data/bird_data/dev.json"))
    be = AnthropicBatchBackend()
    out = ROOT / a.out
    out.mkdir(parents=True, exist_ok=True)
    recs, gold_cache = [], {}
    for f in a.results:
        for line in open(f):
            if not line.strip():
                continue
            d = json.loads(line)
            cid = d["custom_id"][len(a.prefix):] if d["custom_id"].startswith(a.prefix) else d["custom_id"]
            if not cid.startswith("bird"):
                continue
            i, setup = cid[4:].split("__")
            i = int(i)
            q = dev[i]
            g = be.parse_result(d)
            if i not in gold_cache:
                gold_cache[i] = run(q["db_id"], q["SQL"])
            grows, gerr = gold_cache[i]
            sql = extract_sql(g.raw_text, "sqlite", check_functions=False) if g.raw_text else None
            rec = {"i": i, "question_id": q["question_id"], "db": q["db_id"], "difficulty": q["difficulty"], "setup": setup,
                   "input_tokens": g.input_tokens, "output_tokens": g.output_tokens, "stop_reason": g.stop_reason,
                   "backend_error": g.error, "pred_sql": sql}
            if gerr:
                rec["outcome"] = "gold_error"
            elif sql is None:
                rec["outcome"] = "unparseable"
            else:
                rows, err = run(q["db_id"], sql)
                rec["error"] = err
                rec["invalid_column"] = bool(err and "no such column" in err)
                if rows is None:
                    rec["outcome"] = "exec_error"
                else:
                    rec["ex_set"] = set(rows) == set(grows)
                    rec["ex_bag"] = Counter(rows) == Counter(grows)
                    rec["outcome"] = "delivered_correct" if rec["ex_set"] else "delivered_incorrect"
            recs.append(rec)
    with (out / "records.jsonl").open("w") as f:
        for r in recs:
            f.write(json.dumps(r, default=str) + "\n")
    by = defaultdict(list)
    for r in recs:
        by[r["setup"]].append(r)
    summ = {}
    for s, rs in sorted(by.items()):
        n = len(rs)
        oc = Counter(r["outcome"] for r in rs)
        summ[s] = {"n": n, "ex": oc["delivered_correct"] / n, "outcomes": dict(oc),
                   "invalid_column": sum(r.get("invalid_column", False) for r in rs),
                   "ex_by_difficulty": {d: sum(r["outcome"] == "delivered_correct" for r in rs if r["difficulty"] == d) /
                                        max(1, sum(r["difficulty"] == d for r in rs)) for d in ("simple", "moderate", "challenging")},
                   "input_tokens": sum(r["input_tokens"] or 0 for r in rs), "output_tokens": sum(r["output_tokens"] or 0 for r in rs)}
    (out / "summary.json").write_text(json.dumps(summ, indent=1))
    print(json.dumps(summ, indent=1))


if __name__ == "__main__":
    main()
