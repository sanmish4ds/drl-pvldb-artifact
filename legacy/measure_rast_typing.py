#!/usr/bin/env python3
"""Measure RAST T1/T2 typing-rule violation rates on real model-generated SQL,
and check whether T1 (invalid column reference) independently recovers the same
failure population the paper's manual failure taxonomy (Table tab:failures)
already labeled "invalid column reference" -- a cross-check on whether the RAST
compiler described in Sec. rast-typing actually catches what it claims to catch.
"""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VLDB_DIR = ROOT / "ESQ_Bench_VLDB"
sys.path.insert(0, str(VLDB_DIR))
from rast_compiler import check_typing  # noqa: E402

_spec = importlib.util.spec_from_file_location("drl_harness", VLDB_DIR / "drl_telemetry_harness.py")
_drl = importlib.util.module_from_spec(_spec)
sys.modules["drl_harness"] = _drl
_spec.loader.exec_module(_drl)

RESULTS_DIR = ROOT / "experiments" / "results"
SCHEMA_TO_SQL = {
    "SALES_ORDER": "01_t1a_sales_order.sql", "UNIVERSITY": "02_t1b_university.sql",
    "PORTFOLIO_MGMT": "03_t2a_portfolio_mgmt.sql", "HEALTHCARE": "04_t2b_healthcare.sql",
    "CORE_BANKING": "05_t3a_core_banking.sql", "INSURANCE": "06_t3b_insurance.sql",
}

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


def main() -> int:
    sg = _drl.load_schema_graph(ROOT / "schemas" / "postgres")

    overall = {m: {"n": 0, "t1_fail": 0, "t2_fail": 0, "parse_fail": 0} for m in ("gpt4o", "claude", "gemini")}
    # For GPT-4o: does T1-fail-on-EX-failure line up with the manually-labeled
    # invalid-column-reference bucket (47/471 per tab:failures)?
    gpt4o_ex_fail_t1 = 0
    gpt4o_ex_fail_total = 0

    for (model, tier), fname in LATEST_COMPARE.items():
        data = json.loads((RESULTS_DIR / fname).read_text(encoding="utf-8"))
        for r in data.get("model_results", []):
            pred_sql = r.get("pred_sql")
            if not pred_sql:
                continue
            owner = r["schema"]
            src = SCHEMA_TO_SQL.get(owner, "")
            tables = sg.by_source.get(src, {})
            res = check_typing(pred_sql, tables, dialect="postgres")
            overall[model]["n"] += 1
            if res.parse_error:
                overall[model]["parse_fail"] += 1
            if not res.t1_ok:
                overall[model]["t1_fail"] += 1
            if not res.t2_ok:
                overall[model]["t2_fail"] += 1

            if model == "gpt4o" and r.get("executed") and not r.get("ex"):
                gpt4o_ex_fail_total += 1
                if not res.t1_ok:
                    gpt4o_ex_fail_t1 += 1

    print("=== RAST T1/T2 violation rates on model-generated SQL ===")
    for m, d in overall.items():
        print(m, json.dumps(d))

    print(f"\nGPT-4o: T1 fails among executed-but-EX-failing queries: {gpt4o_ex_fail_t1}/{gpt4o_ex_fail_total}")
    print("(paper's manually-labeled 'invalid column reference' bucket: 47/471)")

    out = {"overall": overall,
           "gpt4o_t1_among_ex_failures": {"t1_fail": gpt4o_ex_fail_t1, "total_ex_failures": gpt4o_ex_fail_total}}
    out_path = RESULTS_DIR / "rast_typing_measurement.json"
    out_path.write_text(json.dumps(out, indent=2))
    print(f"\nwrote {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
