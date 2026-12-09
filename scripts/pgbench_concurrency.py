#!/usr/bin/env python3
"""pgbench writer concurrency smoke harness. Box only by default; dedicated disposable DB.
Full Mac run MUST be explicitly authorized after USENIX runs finish.

  python scripts/pgbench_concurrency.py --duration 10 --repeats 2 --scale 2 --writers 2 --analytic-clients 1
  # mac-ready command later: PGHOST=... PGUSER=... python ... --db drl_pgbench --scale 100 --duration 120 --repeats 5

writer_only, cheap/no-admission, cheap/DRL, expensive/no-admission, expensive/DRL.
DRL plan gate enforces: no Seq Scan of pgbench_accounts with est_rows>=10000.
SQL is typed and READ ONLY in the analytic client; pgbench writers run TPC-B-like built-in workload.
Per-transaction pgbench log -> p50/p95/p99 writer latency (ms), TPS. Never interpreted as paper-scale results.
"""
import argparse
import json
import math
import os
import random
import subprocess
import sys
import threading
import time
from pathlib import Path

import psycopg2

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from drl.admission import execute_readonly  # noqa: E402
from drl.pipeline import process_candidate  # noqa: E402

SCHEMA = {"pgbench_accounts": ["aid", "bid", "abalance", "filler"],
          "pgbench_branches": ["bid", "bbalance", "filler"], "pgbench_tellers": ["tid", "bid", "tbalance", "filler"],
          "pgbench_history": ["tid", "bid", "aid", "delta", "mtime", "filler"]}
CHEAP = "SELECT abalance FROM pgbench_accounts WHERE aid = 42"
EXPENSIVE = "SELECT a.bid, SUM(a.abalance), COUNT(DISTINCT a.filler) FROM pgbench_accounts AS a GROUP BY a.bid"


def quantile(xs, p):
    xs = sorted(xs)
    if not xs:
        return None
    return xs[max(0, min(len(xs) - 1, math.ceil(p * len(xs)) - 1))]


def analytic_worker(db, sql, admitted, end, counter, lock):
    c = psycopg2.connect(dbname=db)
    n, rejected, errs = 0, 0, 0
    while time.monotonic() < end:
        try:
            if admitted:
                r = process_candidate(c, sql, SCHEMA, {"pgbench_accounts"}, timeout_ms=30000,
                                      plan_gate="enforce", min_est_rows=10000)
                if r["executed"]:
                    n += 1
                else:
                    rejected += 1
                    # mimic a bounded offered arrival rate, not a CPU-spinning reject loop
                    time.sleep(0.01)
            else:
                execute_readonly(c, sql, timeout_ms=30000)
                n += 1
        except Exception:
            errs += 1
            c.rollback()
    c.close()
    with lock:
        counter["delivered"] += n
        counter["rejected"] += rejected
        counter["errors"] += errs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default="drl_pgbench")
    ap.add_argument("--scale", type=int, default=2)
    ap.add_argument("--duration", type=int, default=10)
    ap.add_argument("--repeats", type=int, default=2)
    ap.add_argument("--writers", type=int, default=2)
    ap.add_argument("--analytic-clients", type=int, default=1)
    ap.add_argument("--out", default="results/pgbench_smoke")
    a = ap.parse_args()
    out = ROOT / a.out
    out.mkdir(parents=True, exist_ok=True)
    subprocess.run(["createdb", a.db], check=False, capture_output=True)
    # Explicitly initialized by pgbench; use only the dedicated DRL db, never arbitrary production DB.
    if not a.db.startswith("drl_"):
        raise SystemExit("refusing to initialize a DB not prefixed drl_")
    subprocess.run(["pgbench", "-i", "-s", str(a.scale), a.db], check=True, capture_output=True)
    modes = [("writer_only", None, False), ("cheap_no_admission", CHEAP, False), ("cheap_DRL", CHEAP, True),
             ("expensive_no_admission", EXPENSIVE, False), ("expensive_DRL", EXPENSIVE, True)]
    results = []
    for repeat in range(a.repeats):
        order = list(modes)
        random.Random(7 + repeat).shuffle(order)
        for name, sql, gate in order:
            c = psycopg2.connect(dbname=a.db)
            c.autocommit = True
            cur = c.cursor()
            cur.execute("VACUUM ANALYZE pgbench_accounts")
            c.close()
            prefix = out / f"{repeat}_{name}"
            counter = dict(delivered=0, rejected=0, errors=0)
            lock = threading.Lock()
            end = time.monotonic() + a.duration + 0.1
            ts = [threading.Thread(target=analytic_worker, args=(a.db, sql, gate, end, counter, lock))
                  for _ in range(a.analytic_clients)] if sql else []
            t0 = time.monotonic()
            for t in ts:
                t.start()
            cmd = ["pgbench", "-T", str(a.duration), "-c", str(a.writers), "-j", str(min(a.writers, 4)),
                   "-l", "--log-prefix", str(prefix), a.db]
            p = subprocess.run(cmd, text=True, capture_output=True)
            elapsed = time.monotonic() - t0
            for t in ts:
                t.join()
            (out / f"{repeat}_{name}.stdout").write_text(p.stdout + p.stderr)
            lat = []
            for f in out.glob(prefix.name + ".*"):
                if f.suffix == ".stdout":
                    continue
                for l in f.read_text().splitlines():
                    parts = l.split()
                    if len(parts) >= 3:
                        lat.append(float(parts[2]) / 1000)
            r = {"repeat": repeat, "mode": name, "n_writer_tx": len(lat), "tps": len(lat) / a.duration,
                 "latency_p50_ms": quantile(lat, .5), "latency_p95_ms": quantile(lat, .95), "latency_p99_ms": quantile(lat, .99),
                 "analytic": counter, "elapsed_s": elapsed, "exit_code": p.returncode}
            results.append(r)
            print(json.dumps(r), flush=True)
    (out / "summary.json").write_text(json.dumps({"config": vars(a), "results": results,
                "warning": "smoke test only: small warm-cache DB, closed-loop load, few repeats; not evidence of production isolation"}, indent=2))


if __name__ == "__main__":
    main()
