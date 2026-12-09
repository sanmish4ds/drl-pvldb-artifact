#!/usr/bin/env python3
"""Concurrent-OLTP impact (sec:eval-oltp), Mac mini. A pgbench TPC-B-like writer runs at fixed client counts
c in {8, 32} on a dedicated drl_pgbench database while read-only NL2SQL traffic is replayed on the SAME server
against the six suite databases:
  none     : writer only
  ungated  : replay every executed claude-sonnet-5-5 B2 query (paired run), read-only txn + timeouts, no plan gate
  gated    : same queries through DRL admission + typing + ENFORCING plan gate (hot relation = >= R rows, node-bound)
Writer TPS and p50/p95/p99 latency come from pgbench per-transaction logs; analytic delivered/rejected/errored
counts and latencies are recorded too. Randomized condition order per repeat. Resumable: finished cells
(<out>/cells/<c>_<rep>_<cond>.json) are skipped. Before each cell the host load is logged; with --max-load the
run waits (up to --max-wait-h) for the 5-min load average to drop below it, and every cell records whether it
ran on a contended host."""
import argparse, json, math, os, random, subprocess, sys, threading, time
from pathlib import Path
import psycopg2
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT / "src"))
from drl.admission import execute_readonly  # noqa: E402
from drl.pipeline import process_candidate  # noqa: E402
from drl.suite import load_schemas  # noqa: E402

def q(xs, p):
    xs = sorted(xs); return xs[max(0, min(len(xs) - 1, math.ceil(p * len(xs)) - 1))] if xs else None
def load5(): return os.getloadavg()[1]
def log(*a): print(time.strftime("%Y-%m-%d %H:%M:%S"), *a, flush=True)

def worker(pool, gated, hot, schemas, end, acc, lock, seed):
    rng = random.Random(seed); items = pool[:]; rng.shuffle(items); conns = {}
    d = r = e = 0; lat = []; i = 0
    while time.monotonic() < end:
        owner, sql = items[i % len(items)]; i += 1
        c = conns.get(owner)
        if c is None:
            c = conns[owner] = psycopg2.connect(dbname=owner.lower())
        t0 = time.monotonic()
        try:
            if gated:
                res = process_candidate(c, sql, schemas[owner].tables, hot[owner], timeout_ms=30000, plan_gate="enforce", min_est_rows=None)
                if res["executed"]: d += 1; lat.append(time.monotonic() - t0)
                elif (res.get("reason") or "").startswith("DB error"): e += 1
                else: r += 1
            else:
                execute_readonly(c, sql, "postgres", 30000); d += 1; lat.append(time.monotonic() - t0)
        except Exception:
            e += 1
            try: c.rollback()
            except Exception: pass
    for c in conns.values(): c.close()
    with lock:
        acc["delivered"] += d; acc["rejected"] += r; acc["errors"] += e; acc["lat"] += lat

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default="drl_pgbench"); ap.add_argument("--scale", type=int, default=100)
    ap.add_argument("--clients", default="8,32"); ap.add_argument("--analytic-clients", type=int, default=4)
    ap.add_argument("--duration", type=int, default=300); ap.add_argument("--repeats", type=int, default=3)
    ap.add_argument("--hot-rows", type=int, default=5000); ap.add_argument("--out", default="results/pgbench_mini")
    ap.add_argument("--max-load", type=float, default=0); ap.add_argument("--max-wait-h", type=float, default=4)
    a = ap.parse_args()
    if not a.db.startswith("drl_"): raise SystemExit("refusing a DB not prefixed drl_")
    out = ROOT / a.out; (out / "cells").mkdir(parents=True, exist_ok=True); (out / "logs").mkdir(exist_ok=True)
    recs = [json.loads(l) for l in open(ROOT / "results/claude/paired_pg_final/records.jsonl")]
    pool = [(r["schema"], r["pred_sql"]) for r in recs if r["setup"] == "B2" and r["outcome"] in ("delivered_correct", "delivered_incorrect") and r.get("pred_sql")]
    schemas = load_schemas("postgres"); hot = {}
    for owner in {o for o, _ in pool}:
        c = psycopg2.connect(dbname=owner.lower()); cur = c.cursor()
        cur.execute("SELECT table_name FROM information_schema.tables WHERE table_schema = 'public' AND table_type = 'BASE TABLE'")
        hot[owner] = set()
        for (t,) in cur.fetchall():   # exact row counts (pg_stat counters reset on restart)
            cur.execute(f'SELECT COUNT(*) FROM "{t}"')
            if cur.fetchone()[0] >= a.hot_rows: hot[owner].add(t)
        c.close()
    log(f"replay pool {len(pool)} queries; hot tables (>= {a.hot_rows} rows): {sum(map(len, hot.values()))}")
    if not (out / "init.done").exists():
        subprocess.run(["createdb", a.db], capture_output=True)
        log(f"pgbench -i -s {a.scale} {a.db}"); subprocess.run(["pgbench", "-i", "-q", "-s", str(a.scale), a.db], check=True, capture_output=True)
        (out / "init.done").write_text(time.strftime("%F %T"))
    conds = ["none", "ungated", "gated"]
    waited = [0.0]
    for cl in [int(x) for x in a.clients.split(",")]:
        for rep in range(a.repeats):
            order = conds[:]; random.Random(1000 * cl + rep).shuffle(order)
            for cond in order:
                cell = out / "cells" / f"c{cl}_r{rep}_{cond}.json"
                if cell.exists(): continue
                if a.max_load:   # --max-wait-h is a TOTAL waiting budget for the whole run, not per cell
                    while load5() > a.max_load and waited[0] < a.max_wait_h * 3600:
                        waited[0] += 300
                        log(f"waiting: 5-min load {load5():.1f} > {a.max_load}"); time.sleep(300)
                la_before = os.getloadavg()
                c = psycopg2.connect(dbname=a.db); c.autocommit = True; c.cursor().execute("VACUUM ANALYZE"); c.close()
                subprocess.run(["psql", "-d", a.db, "-qc", "CHECKPOINT"], capture_output=True)
                prefix = out / "logs" / f"c{cl}_r{rep}_{cond}"
                for f in out.glob("logs/" + prefix.name + ".*"): f.unlink()
                acc = dict(delivered=0, rejected=0, errors=0, lat=[]); lock = threading.Lock()
                end = time.monotonic() + a.duration + 0.5
                ts = [] if cond == "none" else [threading.Thread(target=worker, args=(pool, cond == "gated", hot, schemas, end, acc, lock, 97 * rep + i))
                                                 for i in range(a.analytic_clients)]
                for t in ts: t.start()
                p = subprocess.run(["pgbench", "-T", str(a.duration), "-c", str(cl), "-j", str(min(cl, 4)), "-l", "--log-prefix", str(prefix), a.db],
                                   text=True, capture_output=True)
                for t in ts: t.join()
                lat = []
                for f in out.glob("logs/" + prefix.name + ".*"):
                    for l in f.read_text().splitlines():
                        s = l.split()
                        if len(s) >= 3: lat.append(float(s[2]) / 1000)
                la = os.getloadavg()
                res = {"clients": cl, "repeat": rep, "condition": cond, "duration_s": a.duration, "writer_tx": len(lat), "tps": len(lat) / a.duration,
                       "p50_ms": q(lat, .5), "p95_ms": q(lat, .95), "p99_ms": q(lat, .99), "pgbench_exit": p.returncode,
                       "analytic": {"clients": len(ts), "delivered": acc["delivered"], "rejected": acc["rejected"], "errors": acc["errors"],
                                    "p50_s": q(acc["lat"], .5), "p95_s": q(acc["lat"], .95)},
                       "loadavg_before": la_before, "loadavg_after": la, "contended_host": la_before[1] > (a.max_load or 2.0),
                       "finished_at": time.strftime("%F %T")}
                (prefix.parent / (prefix.name + ".stdout")).write_text(p.stdout + p.stderr)
                cell.write_text(json.dumps(res)); log(json.dumps(res))
    allc = [json.loads(f.read_text()) for f in sorted((out / "cells").glob("*.json"))]
    (out / "summary.json").write_text(json.dumps({"config": vars(a), "pool": len(pool), "cells": allc}, indent=1))
    log("PGBENCH DONE")

if __name__ == "__main__":
    main()
