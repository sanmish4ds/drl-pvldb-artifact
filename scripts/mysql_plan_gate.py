#!/usr/bin/env python3
"""$0, EXPLAIN only: MySQL plan-gate table (the MySQL counterpart of plan_gate_sensitivity.py / tab:plan).
Gold = the suite's MySQL gold SQL. Generated = every executed claude-sonnet-5-5 query of B0/B2/B3 from the
PostgreSQL paired run, transpiled PostgreSQL->MySQL with SQLGlot (no model calls; there is no MySQL-dialect
model run). A query whose transpilation or EXPLAIN fails is 'unchecked'. Hot relation = table with >= r rows
(exact COUNT(*)). Unsafe = any access_type ALL (full table scan) on a hot relation (node-bound, same node).
'correct' for generated queries = the PostgreSQL outcome label. EXPLAIN runs inside START TRANSACTION READ ONLY
with MAX_EXECUTION_TIME and is rolled back (execute_readonly). Writes <out>/mysql_plan_gate.json."""
import argparse, json, os, sys, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT / "src"))
import sqlglot  # noqa: E402
from drl.suite import load_questions, connector  # noqa: E402
from drl.admission import execute_readonly  # noqa: E402
from drl.plan_safety import mysql_scan_nodes  # noqa: E402
ap = argparse.ArgumentParser(); ap.add_argument("--out", default="results/mysql_plan_gate"); ap.add_argument("--limit", type=int, default=0)
a = ap.parse_args(); out = ROOT / a.out; out.mkdir(parents=True, exist_ok=True)
qs = load_questions("mysql"); cf = connector("mysql"); conns, sizes, version = {}, {}, None
def conn(owner):
    global version
    if owner not in conns:
        if os.environ.get("DRL_MYSQL_VIA_SEED"):   # connect exactly as the seed loader that built these DBs does
            sys.path.insert(0, str(ROOT / "_import/schemas/seed")); from dbio import MySQLDB
            c = MySQLDB(owner).con
        else:
            c = cf(owner)
        cur = c.cursor()
        try: cur.execute("SET SESSION explain_json_format_version = 1")
        except Exception: pass
        cur.execute("SELECT VERSION()"); version = cur.fetchone()[0]
        cur.execute("SELECT table_name FROM information_schema.tables WHERE table_schema = DATABASE() AND table_type = 'BASE TABLE'")
        sz = {}
        for (t,) in cur.fetchall():
            cur.execute(f"SELECT COUNT(*) FROM `{t}`"); sz[t.lower()] = cur.fetchone()[0]
        c.rollback(); conns[owner] = c; sizes[owner] = sz
    return conns[owner]
def scans(owner, sql):
    c = conn(owner)
    try:
        rows = execute_readonly(c, sql, "mysql", 10000, explain=True, check_functions=False)
        return {n.relation for n in mysql_scan_nodes(rows[0][0], sql=sql) if n.full_scan}
    except Exception as e:
        try: c.rollback()
        except Exception: pass
        return None
recs = [json.loads(l) for l in open(ROOT / "results/claude/paired_pg_final/records.jsonl")]
t0 = time.time()
sets = {"gold": [(q.schema, scans(q.schema, q.gold_sql), True) for q in (qs[:a.limit] if a.limit else qs)]}
print(f"gold done {len(sets['gold'])} in {time.time()-t0:.0f}s", flush=True)
tr_fail = {}
for s in ("B0", "B2", "B3"):
    L = [r for r in recs if r["setup"] == s and r["outcome"] in ("delivered_correct", "delivered_incorrect") and r.get("pred_sql")]
    if a.limit: L = L[:a.limit]
    rows, nf = [], 0
    for r in L:
        try: my = sqlglot.transpile(r["pred_sql"], read="postgres", write="mysql")[0]
        except Exception: my = None; nf += 1
        rows.append((r["schema"], scans(r["schema"], my) if my else None, r["outcome"] == "delivered_correct"))
    sets[s] = rows; tr_fail[s] = nf
    print(f"{s} done {len(rows)} (transpile failures {nf}) at {time.time()-t0:.0f}s", flush=True)
res = {"engine": version, "generated_sql": "claude-sonnet-5-5 PostgreSQL run, transpiled to MySQL by sqlglot " + sqlglot.__version__,
       "transpile_failures": tr_fail, "max_table_rows": {o: max(v.values()) for o, v in sizes.items()}, "thresholds": {}}
for th in (5000, 10000, 20000, 40000):
    row = {}
    for k, L in sets.items():
        chk = [(o, sc, c) for o, sc, c in L if sc is not None]
        uns = [c for o, sc, c in chk if any(sizes[o].get(t, 0) >= th for t in sc)]
        row[k] = {"total": len(L), "checked": len(chk), "unsafe": len(uns), "unsafe_rate": len(uns) / max(1, len(chk)), "unsafe_and_correct": sum(uns)}
    row["n_hot_tables"] = sum(1 for o in sizes for t, n in sizes[o].items() if n >= th)
    res["thresholds"][th] = row
(out / "mysql_plan_gate.json").write_text(json.dumps(res, indent=1))
for th, row in res["thresholds"].items():
    print(th, row["n_hot_tables"], {k: f"{100*v['unsafe_rate']:.1f}% of {v['checked']}" for k, v in row.items() if k != "n_hot_tables"})
print("DONE", flush=True)
