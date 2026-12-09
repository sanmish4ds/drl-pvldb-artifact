#!/usr/bin/env python3
"""Trap cross-tab on the FROZEN Jul-11 predictions with corrected Definition 3(a).

A trap item (question q, model m) is TESTED only if
  (i)  pred == gold on the original instance D (EX-passing, re-executed on the box seed),
  (ii) distractor == gold on D (witness-equivalent on D), and
  (iii) a perturbed instance D' exists, chosen WITHOUT looking at pred, with gold(D') != distractor(D').
It is CONFIRMED iff pred(D') == distractor(D').  D' is the first separating candidate in a fixed list:
  inject_single_null : single-row NULL (3 deterministic rows) -> all-NULL column; NOT NULL columns are skipped
  null_in_subquery   : one-row NULL in the anti-join's inner FK column (from the repaired distractor)
  inject_orphan_row  : add a child under existing rows (copy-row, new key) to deepen the hierarchy
All perturbations run in a transaction that is ROLLED BACK. Predictions must pass validate_readonly first.
Offline alert = frozen SD_op (EX and not (EM and SR)). Uncertainty: cluster bootstrap by question_id.
Writes results/trap_crosstab_v20.json"""
import glob
import os
import json
import random
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

import psycopg2

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "legacy"))
from drl.admission import validate_readonly  # noqa: E402
from drl.diagnostics import confirm_trap, cross_tab, rows_equal  # noqa: E402

IMP = ROOT / "_import"
_NE = re.compile(r"FROM\s+(\w+)\s+(\w+)\s+WHERE.*?FROM\s+(\w+)\s+(\w+)\s+WHERE\s+(\w+)\.(\w+)\s*=\s*(\w+)\.(\w+)\)", re.I | re.S)


def repair_not_exists(sql):
    m = _NE.search(sql)
    if not m:
        return None, None
    ot, oa, it, ia, la, lc, ra, rc = m.groups()
    fk_a, fk_c = (la, lc) if la == ia else (ra, rc)
    pk_a, pk_c = (la, lc) if la == oa else (ra, rc)
    return (f"SELECT COUNT(*) AS cnt FROM {ot} {oa} WHERE {pk_a}.{pk_c} NOT IN (SELECT {fk_a}.{fk_c} FROM {it} {fk_a})",
            (it, fk_c))


def fetch(con, sql, timeout_ms=10000):
    cur = con.cursor()
    cur.execute("SAVEPOINT q")
    try:
        cur.execute(f"SET LOCAL statement_timeout = {timeout_ms}")
        cur.execute(sql.strip().rstrip(";"))
        rows = cur.fetchall()
        cur.execute("RELEASE SAVEPOINT q")
        return rows
    except Exception:  # noqa: BLE001
        cur.execute("ROLLBACK TO SAVEPOINT q")
        return None


def nullable(con, t, c):
    cur = con.cursor()
    cur.execute("SELECT is_nullable FROM information_schema.columns WHERE table_schema='public' AND table_name=%s AND column_name=%s",
                (t.lower(), c.lower()))
    r = cur.fetchone()
    return bool(r and r[0] == "YES")


def candidates(entry, distractor_meta):
    dp = entry.get("d_prime") or {}
    act = dp.get("action")
    if act == "inject_single_null" and "table" in dp and "column" in dp:
        t, c = dp["table"], dp["column"]
        for k in range(3):
            yield f"single_null[{k}]", ("null_row", t, c, k)
        yield "all_null", ("null_all", t, c)
    elif act == "null_in_subquery" and distractor_meta:
        t, c = distractor_meta
        for k in range(3):
            yield f"fk_null[{k}]", ("null_row", t, c, k)
    elif act == "inject_orphan_row":
        for k in range(3):
            yield f"child_row[{k}]", ("child", dp["table"], dp["child_key"], dp["parent_fk"], k)


def apply(con, spec):
    cur = con.cursor()
    kind = spec[0]
    if kind in ("null_row", "null_all"):
        t, c = spec[1], spec[2]
        if not nullable(con, t, c):
            return False
        if kind == "null_all":
            cur.execute(f'UPDATE "{t}" SET "{c}" = NULL WHERE "{c}" IS NOT NULL')
            return cur.rowcount > 0
        cur.execute(f'SELECT ctid FROM "{t}" WHERE "{c}" IS NOT NULL ORDER BY ctid')
        rows = cur.fetchall()
        if not rows:
            return False
        pick = rows[[0, len(rows) // 2, len(rows) - 1][spec[3]]][0]
        cur.execute(f'UPDATE "{t}" SET "{c}" = NULL WHERE ctid = %s', (pick,))
        return cur.rowcount == 1
    if kind == "child":
        t, key, fk, k = spec[1:]
        cur.execute(f'SELECT "{key}" FROM "{t}" ORDER BY "{key}"')
        keys = [r[0] for r in cur.fetchall()]
        if not keys:
            return False
        parent = keys[[len(keys) - 1, len(keys) // 2, 0][k]]
        cur.execute(f'SELECT MAX("{key}") FROM "{t}"')
        newk = cur.fetchone()[0] + 1
        cur.execute("SAVEPOINT ins")
        try:
            cur.execute(f'''INSERT INTO "{t}" SELECT (jsonb_populate_record(NULL::"{t}",
                to_jsonb(r) || jsonb_build_object(%s, %s, %s, %s))).* FROM "{t}" r WHERE r."{key}" = %s''',
                        (key, newk, fk, parent, parent))
        except Exception:  # noqa: BLE001  (unique/check constraint on copied columns)
            cur.execute("ROLLBACK TO SAVEPOINT ins")
            return False
        return cur.rowcount == 1
    return False


def load_preds():
    out = defaultdict(dict)
    for f in sorted(glob.glob(str(IMP / "experiments/results/esq_tier*_postgres_compare_*.json"))):
        d = json.load(open(f))
        m = d["llm_model"]
        for r in d["model_results"]:
            out[m][r["id"]] = r
    return out


def tb(x):
    return x is True or str(x) == "True"


def bootstrap(labels, B=2000, seed=0):
    """labels: list of (qid, alert, verdict). Cluster bootstrap by qid over tested items."""
    by = defaultdict(list)
    for qid, a, v in labels:
        if v.tested:
            by[qid].append((a, v.confirmed))
    qids = sorted(by)
    rng = random.Random(seed)
    stats = defaultdict(list)
    for _ in range(B):
        s = [x for q in (rng.choice(qids) for _ in qids) for x in by[q]]
        tp = sum(a and c for a, c in s); fp = sum(a and not c for a, c in s); fn = sum((not a) and c for a, c in s)
        stats["confirmed_rate"].append(sum(c for _, c in s) / len(s))
        if tp + fp:
            stats["precision"].append(tp / (tp + fp))
        if tp + fn:
            stats["recall"].append(tp / (tp + fn))
    ci = lambda xs: [sorted(xs)[int(.025 * len(xs))], sorted(xs)[int(.975 * len(xs)) - 1]] if xs else None  # noqa: E731
    return {k: ci(v) for k, v in stats.items()} | {"clusters": len(qids), "B": B}


def main():
    man = json.load(open(IMP / "schemas/questions/sd_manifest_v1.json"))["entries"]
    suite = {q["id"]: q for q in json.load(open(IMP / "schemas/questions/verification_suite_1000.json"))["questions"]}
    preds = load_preds()
    conns = {}
    labels, detail = [], []
    for e in man:
        qid = e["question_id"]
        if qid not in suite:
            continue
        gold = suite[qid].get("pg_gold_sql") or suite[qid]["gold_sql"]
        dist, meta = e["distractor_sql"], None
        if e.get("d_prime", {}).get("action") == "null_in_subquery":
            dist, meta = repair_not_exists(dist)
        db = e["schema"].lower()
        con = conns.setdefault(db, psycopg2.connect(host="127.0.0.1", user="box", password=os.environ.get("PGPASSWORD", ""), dbname=db))
        for model, pr in preds.items():
            p = pr.get(qid)
            if p is None:
                continue
            alert = tb(p.get("sd"))
            psql = p.get("pred_sql")
            rec = {"question_id": qid, "model": model, "pattern": e["sd_pattern"], "action": e.get("d_prime", {}).get("action"),
                   "frozen_ex": tb(p.get("ex")), "sd_op_alert": alert}
            if not psql or not validate_readonly(psql, "postgres").admitted or dist is None:
                v = confirm_trap(None, None, None) if False else None
                from drl.diagnostics import TrapVerdict
                v = TrapVerdict(False, False, "prediction or distractor missing/not admissible")
                rec.update(tested=False, confirmed=False, reason=v.reason, dprime=None)
                labels.append((qid, alert, v)); detail.append(rec); con.rollback(); continue
            g0, p0, d0 = fetch(con, gold), fetch(con, psql), fetch(con, dist)
            con.rollback()
            chosen, gp, pp, dpp = None, None, None, None
            if rows_equal(g0, p0) and rows_equal(g0, d0):
                for name, spec in candidates(e, meta):
                    try:
                        ok = apply(con, spec)
                        if ok:
                            gx, dx = fetch(con, gold), fetch(con, dist)
                            if gx is not None and dx is not None and not rows_equal(gx, dx):
                                chosen, gp, dpp = name, gx, dx
                                pp = fetch(con, psql)       # pred evaluated only after D' is fixed
                                break
                    finally:
                        con.rollback()
            v = confirm_trap(g0, p0, d0, gp, pp, dpp) if chosen else confirm_trap(g0, p0, d0, None, None, None)
            if not chosen and rows_equal(g0, p0) and rows_equal(g0, d0):
                from drl.diagnostics import TrapVerdict
                v = TrapVerdict(False, False, "no separating perturbation among candidates")
            rec.update(tested=v.tested, confirmed=v.confirmed, reason=v.reason, dprime=chosen)
            labels.append((qid, alert, v))
            detail.append(rec)
    ct = cross_tab([(a, v) for _, a, v in labels])
    tested = [d for d in detail if d["tested"]]
    out = {"definition": "3(a) corrected: confirmed only on a pred-independent D' where gold != distractor",
           "items": len(detail), "manifest_entries_in_suite": len({d['question_id'] for d in detail}),
           "cross_tab": ct, "tested": len(tested), "confirmed": sum(d["confirmed"] for d in tested),
           "confirmed_rate_on_tested": (sum(d["confirmed"] for d in tested) / len(tested)) if tested else None,
           "precision": (ct["tp"] / (ct["tp"] + ct["fp"])) if ct["tp"] + ct["fp"] else None,
           "recall": (ct["tp"] / (ct["tp"] + ct["fn"])) if ct["tp"] + ct["fn"] else None,
           "bootstrap95": bootstrap(labels),
           "untested_reasons": Counter(d["reason"] for d in detail if not d["tested"]),
           "by_pattern": {}, "by_model": {}, "legacy_jul_claim": "107/176 = 60.8% (any EX-passing on original confirmed)",
           "detail": detail}
    for key in ("pattern", "model"):
        agg = defaultdict(lambda: Counter())
        for d in detail:
            agg[d[key]]["items"] += 1
            agg[d[key]]["tested"] += d["tested"]
            agg[d[key]]["confirmed"] += d["confirmed"]
            agg[d[key]]["alert_on_tested"] += d["tested"] and d["sd_op_alert"]
        out["by_" + key] = {k: dict(v) for k, v in agg.items()}
    (ROOT / "results" / "trap_crosstab_v20.json").write_text(json.dumps(out, indent=1, default=str))
    print(json.dumps({k: v for k, v in out.items() if k != "detail"}, indent=1, default=str))


if __name__ == "__main__":
    main()
