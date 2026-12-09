#!/usr/bin/env python3
"""Manual plan-audit sheet (blank labels; nothing is pre-filled for the auditor). $0, box PG17, EXPLAIN only.
Stratified random sample (random.Random(2026)): 50 queries the node-bound gate flags at r=5,000 and 50 it passes,
drawn from gold SQL and the executed claude-sonnet-5-5 B0/B2/B3 queries. For each: the SQL, the gate verdict,
the scan nodes (relation, access, planner estimated rows, table rows), and EMPTY columns for the auditor.
Writes audit/plan_audit_sheet.csv (blind: no gate verdict, source, or correctness), audit/plan_audit_key.csv (the hidden verdicts), and audit/plan_audit_plans.jsonl (full JSON plans, same item_id)."""
import csv, json, random, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT / "src"))
from drl.suite import load_questions, connector  # noqa
from drl.admission import execute_readonly  # noqa
from drl.plan_safety import pg_scan_nodes  # noqa
TH = 5000
qs = {q.id: q for q in load_questions("postgres")}; cf = connector("postgres"); conns, sizes = {}, {}
def explain(owner, sql):
    if owner not in conns:
        conns[owner] = cf(owner); cur = conns[owner].cursor()
        cur.execute("SELECT relname, n_live_tup FROM pg_stat_user_tables"); sizes[owner] = dict(cur.fetchall()); conns[owner].rollback()
    try:
        plan = execute_readonly(conns[owner], sql, "postgres", 5000, explain=True, check_functions=False)[0][0]
        return plan, pg_scan_nodes(plan)
    except Exception:
        conns[owner].rollback(); return None, None
cands = [("gold", q.id, q.schema, q.gold_sql, True) for q in qs.values()]
for l in open(ROOT / "results/claude/paired_pg_final/records.jsonl"):
    r = json.loads(l)
    if r["setup"] in ("B0", "B2", "B3") and r["outcome"] in ("delivered_correct", "delivered_incorrect") and r.get("pred_sql"):
        cands.append((r["setup"], r["qid"], r["schema"], r["pred_sql"], r["outcome"] == "delivered_correct"))
rng = random.Random(2026); rng.shuffle(cands)
flag, ok, rows, plans = [], [], [], []
for src, qid, owner, sql, correct in cands:
    if len(flag) >= 50 and len(ok) >= 50: break
    plan, nodes = explain(owner, sql)
    if plan is None: continue
    hot = [n for n in nodes if n.access in ("Seq Scan", "Parallel Seq Scan") and sizes[owner].get(n.relation, 0) >= TH]
    bucket = flag if hot else ok
    if len(bucket) >= 50: continue
    item = f"PA{len(flag) + len(ok) + 1:03d}"
    bucket.append(item)
    rows.append({"item_id": item, "source": src, "qid": qid, "schema": owner, "question": qs[qid].question, "sql": sql,
                 "answer_correct": correct, "gate_verdict_r5000": "FLAGGED (full scan of hot relation)" if hot else "PASS",
                 "hot_relations_full_scanned": ";".join(sorted({n.relation for n in hot})),
                 "scan_nodes": "; ".join(f"{n.relation}:{n.access}:est_rows={n.est_rows}:table_rows={sizes[owner].get(n.relation)}" for n in nodes),
                 "AUDITOR_plan_is_expensive_for_OLTP (Y/N)": "", "AUDITOR_should_gate_block (Y/N)": "",
                 "AUDITOR_cheaper_equivalent_exists (Y/N/?)": "", "AUDITOR_notes": ""})
    plans.append({"item_id": item, "plan": plan})
rng.shuffle(rows)  # blind order: flagged and passed items interleaved
out = ROOT / "audit"; out.mkdir(exist_ok=True)
KEY = ("gate_verdict_r5000", "hot_relations_full_scanned", "answer_correct", "source")   # hidden from the auditor (blind)
with open(out / "plan_audit_sheet.csv", "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=[k for k in rows[0] if k not in KEY]); w.writeheader(); w.writerows([{k: v for k, v in r.items() if k not in KEY} for r in rows])
with open(out / "plan_audit_key.csv", "w", newline="") as f:
    w = csv.DictWriter(f, fieldnames=["item_id", *KEY]); w.writeheader(); w.writerows([{k: r[k] for k in ("item_id", *KEY)} for r in rows])
with open(out / "plan_audit_plans.jsonl", "w") as f:
    for p in plans: f.write(json.dumps(p) + "\n")
print(len(rows), "items;", len(flag), "flagged,", len(ok), "passed")
