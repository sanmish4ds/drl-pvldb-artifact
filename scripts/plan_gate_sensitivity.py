#!/usr/bin/env python3
"""$0: PG plan-gate sensitivity to the hot-table row threshold (EXPLAIN only, read-only, rollback).
Writes results/plan_gate_sensitivity.json."""
import json, sys
from collections import defaultdict
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT / "src"))
from drl.suite import load_questions, connector  # noqa: E402
from drl.admission import execute_readonly  # noqa: E402
from drl.plan_safety import pg_scan_nodes  # noqa: E402
qs = load_questions("postgres"); cf = connector("postgres"); conns = {}; sizes = {}
recs = [json.loads(l) for l in open(ROOT / "results/claude/paired_pg_final/records.jsonl")]
def scans(owner, sql):
    if owner not in conns:
        conns[owner] = cf(owner); cur = conns[owner].cursor()
        cur.execute("SELECT relname, n_live_tup FROM pg_stat_user_tables"); sizes[owner] = dict(cur.fetchall()); conns[owner].rollback()
    try:
        rows = execute_readonly(conns[owner], sql, "postgres", 5000, explain=True, check_functions=False)
        return {n.relation for n in pg_scan_nodes(rows[0][0]) if n.access in ("Seq Scan", "Parallel Seq Scan")}
    except Exception:
        conns[owner].rollback(); return None
sets = {"gold": [(q.schema, scans(q.schema, q.gold_sql), True) for q in qs]}
for s in ("B0", "B2", "B3"):
    sets[s] = [(r["schema"], scans(r["schema"], r["pred_sql"]), r["outcome"] == "delivered_correct") for r in recs
               if r["setup"] == s and r["outcome"] in ("delivered_correct", "delivered_incorrect") and r.get("pred_sql")]
out = {"max_table_rows": {o: max(v.values()) for o, v in sizes.items()}, "thresholds": {}}
for th in (5000, 10000, 20000, 40000):
    row = {}
    for k, L in sets.items():
        chk = [(o, sc, c) for o, sc, c in L if sc is not None]
        uns = [c for o, sc, c in chk if any(sizes[o].get(t, 0) >= th for t in sc)]
        row[k] = {"checked": len(chk), "unsafe": len(uns), "unsafe_rate": len(uns) / len(chk), "unsafe_and_correct": sum(uns)}
    row["n_hot_tables"] = sum(1 for o in sizes for t, n in sizes[o].items() if n >= th)
    out["thresholds"][th] = row
(ROOT / "results/plan_gate_sensitivity.json").write_text(json.dumps(out, indent=1))
print(json.dumps(out, indent=1))
