#!/usr/bin/env python3
"""Summarize results/pgbench_mini/summary.json (Mac mini, PG, pgbench writers + 4 analytic clients): means over repeats per (clients, condition)."""
import json, statistics as st, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
d = json.load(open(ROOT / "results/pgbench_mini/summary.json")); out = {"config": d["config"], "pool": d["pool"], "groups": {}}
G = {}
for c in d["cells"]: G.setdefault((c["clients"], c["condition"]), []).append(c)
f = lambda xs: {"mean": st.mean(xs), "min": min(xs), "max": max(xs), "sd": st.stdev(xs) if len(xs) > 1 else 0.0, "vals": xs}
for (cl, cond), cs in sorted(G.items()):
    e = {"n_repeats": len(cs), "tps": f([c["tps"] for c in cs]), "p50_ms": f([c["p50_ms"] for c in cs]), "p95_ms": f([c["p95_ms"] for c in cs]),
         "p99_ms": f([c["p99_ms"] for c in cs]), "analytic_delivered_mean": st.mean(c["analytic"]["delivered"] for c in cs),
         "analytic_rejected_mean": st.mean(c["analytic"]["rejected"] for c in cs), "analytic_errors_mean": st.mean(c["analytic"]["errors"] for c in cs),
         "loadavg1_before": [c["loadavg_before"][0] for c in cs], "loadavg1_after": [c["loadavg_after"][0] for c in cs],
         "contended_host": [c["contended_host"] for c in cs], "pgbench_exit": [c["pgbench_exit"] for c in cs]}
    out["groups"][f"c{cl}|{cond}"] = e
    print(f"c={cl:2d} {cond:8s} n={len(cs)} TPS {e['tps']['mean']:.0f} [{e['tps']['min']:.0f},{e['tps']['max']:.0f}] p50 {e['p50_ms']['mean']:.3f} p95 {e['p95_ms']['mean']:.2f} p99 {e['p99_ms']['mean']:.1f} "
          f"deliv {e['analytic_delivered_mean']:.0f} rej {e['analytic_rejected_mean']:.0f} err {e['analytic_errors_mean']:.1f} la_before {max(e['loadavg1_before']):.2f} contended {any(e['contended_host'])}")
for cl in (8, 32):
    b = out["groups"][f"c{cl}|none"]["tps"]["mean"]
    for cond in ("ungated", "gated"):
        out["groups"][f"c{cl}|{cond}"]["tps_vs_none_pct"] = 100 * (out["groups"][f"c{cl}|{cond}"]["tps"]["mean"] / b - 1)
        print(cl, cond, f"TPS vs none {out['groups'][f'c{cl}|{cond}']['tps_vs_none_pct']:+.1f}%")
(ROOT / "results/pgbench_mini/pgbench_summary.json").write_text(json.dumps(out, indent=1))
