#!/usr/bin/env python3
"""$0, deterministic analyses for the rebuilt PVLDB paper (no LLM calls).
Inputs: results/claude/paired_pg_final/records.jsonl (claude-sonnet-5-5 paired run),
        _import/experiments/results/*.json (frozen Jul-11 three-vendor predictions, B1-hint),
        the PG DDL and local PostgreSQL 17 (EXPLAIN only, READ ONLY txn, rollback).
Writes results/paper_v20_analysis.json."""
import glob, json, math, statistics, sys, time
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from drl.suite import load_questions, load_schemas, connector  # noqa: E402
from drl.routers import drl_route  # noqa: E402
from drl.admission import execute_readonly  # noqa: E402
from drl.plan_safety import plan_safety_compliant  # noqa: E402

SETUPS = ["B0", "B1", "LEX", "B2", "B2NH", "B3", "ORACLE"]


def wilson(k, n, z=1.96):
    if n == 0:
        return [None, None]
    p = k / n; d = 1 + z * z / n; c = p + z * z / (2 * n)
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return [(c - h) / d, (c + h) / d]


def pct(xs, p):
    xs = sorted(xs); i = min(len(xs) - 1, max(0, int(math.ceil(p / 100 * len(xs))) - 1)); return xs[i]


out = {}
recs = [json.loads(l) for l in open(ROOT / "results/claude/paired_pg_final/records.jsonl")]
by = defaultdict(dict)
for r in recs:
    by[r["setup"]][r["qid"]] = r
ok = lambda r: r["outcome"] == "delivered_correct"  # noqa: E731

# 1) EX by tier / schema / category
for key, fn in (("tier", lambda r: r["qid"][1]), ("schema", lambda r: r["schema"]), ("category", lambda r: r["category"])):
    tab = {}
    for s in SETUPS:
        g = defaultdict(list)
        for r in by[s].values():
            g[fn(r)].append(ok(r))
        tab[s] = {k: {"n": len(v), "ex": sum(v) / len(v), "wilson95": wilson(sum(v), len(v))} for k, v in sorted(g.items())}
    out[f"ex_by_{key}"] = tab

# 2) outcome breakdown with routing coverage
ob = {}
for s in SETUPS:
    c = Counter()
    for r in by[s].values():
        cov = r["route"]["covering"]
        o = r["outcome"]
        if o == "delivered_correct":
            c["correct"] += 1
        elif o == "delivered_incorrect":
            c["wrong_covering" if cov else "wrong_noncovering"] += 1
        elif o == "exec_error":
            c["exec_error"] += 1
        else:
            c["no_sql_or_rejected"] += 1
    ob[s] = dict(c)
out["outcomes"] = ob

# 3) router latency, 5 trials over the suite, both modes
qs = load_questions("postgres")
sch = load_schemas("postgres")
lat = {"hint": [], "hintfree": []}
for trial in range(5):
    for q in qs:
        si = sch[q.schema]
        for mode, hints in (("hint", si.hints_for_boost), ("hintfree", None)):
            t0 = time.perf_counter(); drl_route(si.tables, si.graph, q.question, hints, 5); lat[mode].append((time.perf_counter() - t0) * 1000)
out["router_latency_ms"] = {m: {"n": len(v), "p50": pct(v, 50), "p95": pct(v, 95), "max": max(v)} for m, v in lat.items()}

# 4) column-name reuse per schema
reuse = {}
for owner, si in sch.items():
    cnt = Counter(c for cols in si.tables.values() for c in set(cols))
    reuse[owner] = {"tables": len(si.tables), "names_in_ge7_tables": sum(1 for v in cnt.values() if v >= 7),
                    "status_tables": cnt.get("status", 0), "created_at_tables": cnt.get("created_at", 0),
                    "max_reuse": cnt.most_common(1)[0]}
out["column_reuse"] = reuse

# 5) frozen Jul-11 three-vendor predictions (B1-hint context)
leg = {}
for tag, pat in (("gpt-4o", "openai_gpt_4o"), ("claude-sonnet-4-5", "anthropic_claude"), ("gemini-2.5-flash", "google_gemini")):
    d = {"tiers": {}, "n": 0, "ex": 0, "executed": 0, "generated": 0, "max_latency": (0, None)}
    for f in sorted(glob.glob(str(ROOT / f"_import/experiments/results/esq_tier*_{pat}*.json"))):
        j = json.load(open(f)); t = j["tier"]; mr = j["model_results"]
        d["tiers"][t] = {"n": len(mr), "ex": sum(bool(r.get("ex")) for r in mr)}
        for r in mr:
            d["n"] += 1; d["ex"] += bool(r.get("ex")); d["executed"] += bool(r.get("executed")); d["generated"] += bool(r.get("generated"))
            if r.get("executed") and (r.get("latency_ms") or 0) > d["max_latency"][0]:
                d["max_latency"] = (r["latency_ms"], r["id"])
    d["ex_wilson95"] = wilson(d["ex"], d["n"])
    leg[tag] = d
out["legacy_three_vendor_b1hint"] = leg

# 6) PG plan gate on gold and on every setup's delivered SQL (EXPLAIN only)
conn_f = connector("postgres")
hot = {}
for owner in sch:
    c = conn_f(owner); cur = c.cursor(); cur.execute("SELECT relname, n_live_tup FROM pg_stat_user_tables"); rows = cur.fetchall(); c.rollback(); c.close()
    hot[owner] = sorted(t for t, n in rows if (n or 0) >= 5000)
out["hot_tables_min5000"] = hot
conns = {}
def verdict(owner, sql):
    if owner not in conns:
        conns[owner] = conn_f(owner)
    c = conns[owner]
    try:
        rows = execute_readonly(c, sql, "postgres", 5000, explain=True, check_functions=False)
        v = plan_safety_compliant(rows[0][0], "postgres", hot[owner], sql=sql)
        return "unchecked" if not v.checked else ("safe" if v.safe else "unsafe")
    except Exception:  # noqa: BLE001
        try: c.rollback()
        except Exception: pass  # noqa: E701
        return "unchecked"
gold = {q.id: (q.schema, q.gold_sql) for q in qs}
pv = {"gold": {qid: verdict(o, s) for qid, (o, s) in gold.items()}}
for s in SETUPS:
    pv[s] = {qid: verdict(r["schema"], r["pred_sql"]) for qid, r in by[s].items()
             if r["outcome"] in ("delivered_correct", "delivered_incorrect") and r.get("pred_sql")}
matched = set(pv["gold"])
for s in SETUPS:
    matched &= {q for q, v in pv[s].items() if v != "unchecked"}
matched &= {q for q, v in pv["gold"].items() if v != "unchecked"}
psc = {}
for k, m in pv.items():
    c = Counter(m.values())
    cm = Counter(m[q] for q in matched)
    psc[k] = {"n": len(m), "counts": dict(c), "unsafe_rate": c["unsafe"] / max(1, c["safe"] + c["unsafe"]),
              "matched_n": len(matched), "matched_unsafe": cm["unsafe"], "matched_unsafe_rate": cm["unsafe"] / max(1, len(matched))}
out["pg_plan_gate"] = psc
# unsafe among correct vs incorrect answers (B0)
for s in ("B0", "B2", "B3"):
    cc = Counter((by[s][q]["outcome"], v) for q, v in pv[s].items())
    out["pg_plan_gate"][s]["by_outcome"] = {f"{a}|{b}": n for (a, b), n in cc.items()}
for c in conns.values():
    c.close()
(ROOT / "results/paper_v20_analysis.json").write_text(json.dumps(out, indent=1, default=str))
print(json.dumps({k: out[k] for k in ("outcomes", "router_latency_ms", "column_reuse", "pg_plan_gate", "hot_tables_min5000")}, indent=1, default=str))
