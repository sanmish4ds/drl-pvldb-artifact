#!/usr/bin/env python3
"""Measure Plan Safety Compliance (PSC) on model-generated SQL, not gold SQL.

The paper's Table tab:middleware originally reported PSC only on gold SQL,
flagging model-output PSC as future work (Sec. limits). This script closes
that gap: for each executed model prediction in the corrected schema_linked
compare JSONs (GPT-4o / Claude / Gemini, all 3 tiers), it applies the B3
NULL-safeguard rewrite (COALESCE insertion) and runs live EXPLAIN on
PostgreSQL, then computes PSC exactly as run_drl_baselines.py does for gold
SQL, so the two are directly comparable.

Usage:
  PGUSER=sanjaymishra PGPASSWORD=<set from environment> experiments/measure_psc_model_sql.py
"""
from __future__ import annotations

import importlib.util
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VLDB_DIR = ROOT / "ESQ_Bench_VLDB"
sys.path.insert(0, str(ROOT / "schemas" / "seed"))
from dbio import open_db  # noqa: E402

_spec = importlib.util.spec_from_file_location("drl_harness", VLDB_DIR / "drl_telemetry_harness.py")
_drl = importlib.util.module_from_spec(_spec)
sys.modules["drl_harness"] = _drl
_spec.loader.exec_module(_drl)

RESULTS_DIR = ROOT / "experiments" / "results"
HOT_TABLES = frozenset({"orders", "transactions", "order_lines", "payments"})
AGG_RE = re.compile(r"\b(SUM|AVG|MIN|MAX)\s*\(\s*(?!COALESCE)([a-z_][a-z0-9_]*)", re.I)

LATEST_COMPARE = {
    ("gpt4o", 1): "esq_tier1_openai_gpt_4o_schema_linked_postgres_compare_20260711_142921.json",
    ("gpt4o", 2): "esq_tier2_openai_gpt_4o_schema_linked_postgres_compare_20260711_165156.json",
    ("gpt4o", 3): "esq_tier3_openai_gpt_4o_schema_linked_postgres_compare_20260711_165335.json",
    ("claude", 1): "esq_tier1_anthropic_claude_sonnet_4_5_schema_linked_postgres_compare_20260711_145142.json",
    ("claude", 2): "esq_tier2_anthropic_claude_sonnet_4_5_schema_linked_postgres_compare_20260711_165948.json",
    ("claude", 3): "esq_tier3_anthropic_claude_sonnet_4_5_schema_linked_postgres_compare_20260711_170105.json",
    ("gemini", 1): "esq_tier1_google_gemini_2_5_flash_schema_linked_postgres_compare_20260711_143232.json",
    ("gemini", 2): "esq_tier2_google_gemini_2_5_flash_schema_linked_postgres_compare_20260711_165833.json",
    ("gemini", 3): "esq_tier3_google_gemini_2_5_flash_schema_linked_postgres_compare_20260711_170346.json",
}


def apply_null_safeguards(sql: str) -> str:
    def repl(m):
        fn, col = m.group(1), m.group(2)
        return f"{fn}(COALESCE({col}, 0)"
    return AGG_RE.sub(repl, sql)


def explain(con, sql: str) -> str | None:
    cur = con.cursor()
    try:
        cur.execute(f"EXPLAIN (FORMAT TEXT) {sql.strip().rstrip(';')}")
        return "\n".join(r[0] for r in cur.fetchall())
    except Exception:
        return None
    finally:
        con.rollback()


def main() -> int:
    conns: dict[str, object] = {}

    def get_conn(owner: str):
        if owner not in conns:
            conns[owner] = open_db("postgres", owner).con
        return conns[owner]

    overall = {"gpt4o": {"b2_checked": 0, "b2_safe": 0, "b3_checked": 0, "b3_safe": 0},
               "claude": {"b2_checked": 0, "b2_safe": 0, "b3_checked": 0, "b3_safe": 0},
               "gemini": {"b2_checked": 0, "b2_safe": 0, "b3_checked": 0, "b3_safe": 0}}
    per_tier = {m: {1: dict(b2_checked=0, b2_safe=0, b3_checked=0, b3_safe=0),
                    2: dict(b2_checked=0, b2_safe=0, b3_checked=0, b3_safe=0),
                    3: dict(b2_checked=0, b2_safe=0, b3_checked=0, b3_safe=0)}
                for m in overall}

    for (model, tier), fname in LATEST_COMPARE.items():
        data = json.loads((RESULTS_DIR / fname).read_text(encoding="utf-8"))
        for r in data.get("model_results", []):
            if not r.get("executed") or not r.get("pred_sql"):
                continue
            owner = r["schema"]
            pred_sql = r["pred_sql"]
            con = get_conn(owner)

            # B2 (pruning only, no safeguard rewrite): EXPLAIN raw model SQL.
            plan_b2 = explain(con, pred_sql)
            checked_b2 = plan_b2 is not None
            safe_b2 = _drl.plan_safety_compliant(plan_b2, HOT_TABLES)

            # B3 (+ NULL safeguard rewrite): EXPLAIN the COALESCE-rewritten SQL.
            safe_sql = apply_null_safeguards(pred_sql)
            plan_b3 = explain(con, safe_sql)
            checked_b3 = plan_b3 is not None
            safe_b3 = _drl.plan_safety_compliant(plan_b3, HOT_TABLES)

            for d in (overall[model], per_tier[model][tier]):
                d["b2_checked"] += int(checked_b2)
                d["b2_safe"] += int(checked_b2 and safe_b2)
                d["b3_checked"] += int(checked_b3)
                d["b3_safe"] += int(checked_b3 and safe_b3)

    for c in conns.values():
        try:
            c.close()
        except Exception:
            pass

    def pct(safe, checked):
        return round(100.0 * safe / checked, 1) if checked else None

    out = {"overall": {}, "per_tier": {}}
    print("=== Model-generated PSC (live EXPLAIN, PostgreSQL) ===")
    for model, d in overall.items():
        rec = {
            "b2_checked": d["b2_checked"], "b2_psc_pct": pct(d["b2_safe"], d["b2_checked"]),
            "b3_checked": d["b3_checked"], "b3_psc_pct": pct(d["b3_safe"], d["b3_checked"]),
        }
        out["overall"][model] = rec
        print(model, json.dumps(rec))
    for model, tiers in per_tier.items():
        out["per_tier"][model] = {}
        for tier, d in tiers.items():
            rec = {
                "b2_checked": d["b2_checked"], "b2_psc_pct": pct(d["b2_safe"], d["b2_checked"]),
                "b3_checked": d["b3_checked"], "b3_psc_pct": pct(d["b3_safe"], d["b3_checked"]),
            }
            out["per_tier"][model][tier] = rec

    out_path = RESULTS_DIR / "psc_model_sql.json"
    out_path.write_text(json.dumps(out, indent=2))
    print(f"\nwrote {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
