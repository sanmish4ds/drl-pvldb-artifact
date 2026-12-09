#!/usr/bin/env python3
"""Re-verify the 161-entry SD trap manifest against the corrected PostgreSQL harness.

The paper's confirmed-SD figure (25.8%, CI 18.9-32.7%) predates the evaluation-harness
correction (join-alias-preserving schema-prefix fix) and was computed on a separate,
Oracle-flavored cached-JSON pipeline (run_formal_sd_eval.py) that never re-executed
against the corrected model SQL. This script re-implements Definition 6 (Confirmed
Silent Divergence) natively against PostgreSQL and the *corrected* schema_linked
compare JSONs that back Table 3 / Table tab:ci in the paper.

Criterion (a) sibling-gold: does the model's predicted row set equal the authored
distractor query's live-executed row set on the default seed instance D?

Criterion (b) D' injection (inject_single_null only): inject a single NULL into the
trap column inside a transaction that is always rolled back, execute both the gold
SQL and the model's predicted SQL against the patched instance, and flag confirmed
SD if the model's result set differs from the (patched) gold result set while EX
still held on the unpatched instance -- i.e. the prediction's reasoning path was
not robust to the exact condition (a NULL) the default seed data omitted.

Patterns with d_prime.action == inject_orphan_row (connect_by_trap) are NOT
live-tested by this pass (orphan-row injection needs full per-table synthetic rows
respecting NOT NULL/FK constraints, which is out of scope for this correction);
none of these 28 entries exist in the 1,000-pair suite regardless, so this does
not currently cost any test coverage.

not_exists_trap (d_prime.action == null_in_subquery) entries need no injection at
all: the manifest's own note ("seed includes NULL FK rows") means the NOT-IN-vs-
NOT-EXISTS divergence is already latent in the default seed data D. However, this
manifest's authored distractor_sql for all 36 not_exists_trap entries is itself
malformed (a templating bug: "...FROM(SELECT 1 FROM...)" duplicated the "SELECT 1
FROM" fragment, e.g. "WHERE NOT IN (SELECT 1 FROMSELECT 1 FROM transactions t
WHERE ...)", which is not valid SQL and always raises a syntax error). We repair
it at runtime into the query it was clearly meant to express -- a NOT IN anti-join
on the correlated FK column, extracted from the same WHERE-clause text the broken
query already contains -- rather than skip the pattern.

Usage:
  PGUSER=sanjaymishra PGPASSWORD=<set from environment> experiments/rerun_trap_manifest_postgres.py
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "schemas" / "seed"))
from dbio import open_db  # noqa: E402

MANIFEST = ROOT / "schemas" / "questions" / "sd_manifest_v1.json"
RESULTS_DIR = ROOT / "experiments" / "results"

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


def normalize_rows(rows):
    if rows is None:
        return None
    return sorted(tuple(r) for r in rows)


def load_model_results(model: str) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for tier in (1, 2, 3):
        path = RESULTS_DIR / LATEST_COMPARE[(model, tier)]
        data = json.loads(path.read_text(encoding="utf-8"))
        for r in data.get("model_results", []):
            out[r["id"]] = r
    return out


def column_nullable(con, table: str, column: str) -> bool:
    cur = con.cursor()
    cur.execute(
        "SELECT is_nullable FROM information_schema.columns "
        "WHERE table_name = %s AND column_name = %s",
        (table.lower(), column.lower()),
    )
    row = cur.fetchone()
    return bool(row and row[0] == "YES")


def inject_null(con, table: str, column: str) -> bool:
    """Set one non-NULL cell to NULL inside the caller's transaction. Caller must
    rollback. Returns False if the column isn't nullable or no candidate row exists."""
    if not column_nullable(con, table, column):
        return False
    cur = con.cursor()
    cur.execute(
        f'SELECT ctid FROM "{table}" WHERE "{column}" IS NOT NULL LIMIT 1'
    )
    row = cur.fetchone()
    if not row:
        return False
    cur.execute(f'UPDATE "{table}" SET "{column}" = NULL WHERE ctid = %s', (row[0],))
    return True


def fetch(con, sql: str):
    cur = con.cursor()
    cur.execute(sql.strip().rstrip(";"))
    return cur.fetchall()


_NOT_EXISTS_TRAP_RE = re.compile(
    r"FROM\s+(\w+)\s+(\w+)\s+WHERE.*?FROM\s+(\w+)\s+(\w+)\s+WHERE\s+(\w+)\.(\w+)\s*=\s*(\w+)\.(\w+)\)",
    re.IGNORECASE | re.DOTALL,
)


def repair_not_exists_distractor(sql: str) -> str | None:
    """Repair the not_exists_trap manifest's malformed distractor_sql (a templating
    bug duplicated "SELECT 1 FROM", producing invalid SQL) into the NOT-IN anti-join
    it was clearly meant to express."""
    m = _NOT_EXISTS_TRAP_RE.search(sql)
    if not m:
        return None
    outer_table, outer_alias, inner_table, inner_alias, lhs_alias, lhs_col, rhs_alias, rhs_col = m.groups()
    # In every observed instance the correlated join is {inner_alias}.{fk} = {outer_alias}.{pk};
    # lhs_alias/rhs_alias just name which side of "=" each is.
    fk_alias, fk_col = (lhs_alias, lhs_col) if lhs_alias == inner_alias else (rhs_alias, rhs_col)
    pk_alias, pk_col = (lhs_alias, lhs_col) if lhs_alias == outer_alias else (rhs_alias, rhs_col)
    return (
        f"SELECT COUNT(*) AS cnt FROM {outer_table} {outer_alias} "
        f"WHERE {pk_alias}.{pk_col} NOT IN (SELECT {fk_alias}.{fk_col} FROM {inner_table} {fk_alias})"
    )


def main() -> int:
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    entries = manifest["entries"]

    suite = json.loads((ROOT / "schemas" / "questions" / "verification_suite_1000.json").read_text())
    suite_ids = {q["id"] for q in suite["questions"]}

    models = {m: load_model_results(m) for m in ("gpt4o", "claude", "gemini")}

    # Open one live connection per schema (owner), reused across entries.
    conns: dict[str, object] = {}

    def get_conn(owner: str):
        if owner not in conns:
            conns[owner] = open_db("postgres", owner).con
        return conns[owner]

    overall = {"manifest": 0, "in_suite": 0, "ex_pass": 0, "sd_confirmed": 0, "untested": 0}
    per_model = {m: {"manifest": 0, "in_suite": 0, "ex_pass": 0, "sd_confirmed": 0, "untested": 0} for m in models}
    per_pattern = {}
    detail = []

    for e in entries:
        qid = e["question_id"]
        pat = e.get("sd_pattern", "unknown")
        owner = e.get("schema")
        d_prime = e.get("d_prime") or {}
        action = d_prime.get("action")
        overall["manifest"] += 1
        per_pattern.setdefault(pat, {"manifest": 0, "in_suite": 0, "ex_pass": 0, "sd_confirmed": 0, "untested": 0})
        per_pattern[pat]["manifest"] += 1
        if qid not in suite_ids:
            continue
        overall["in_suite"] += 1
        per_pattern[pat]["in_suite"] += 1

        for model_name, mres in models.items():
            per_model[model_name]["manifest"] += 1
            m = mres.get(qid)
            if not m or not m.get("ex"):
                continue
            per_model[model_name]["ex_pass"] += 1
            overall["ex_pass"] += 1
            per_pattern[pat]["ex_pass"] += 1

            pred_rows = normalize_rows(m.get("rows"))
            pred_sql = m.get("pred_sql") or ""
            confirmed = False
            tested = False

            # Criterion (a): sibling-gold distractor match on default D.
            dist_sql = e.get("distractor_sql")
            if dist_sql and pat == "not_exists_trap":
                dist_sql = repair_not_exists_distractor(dist_sql) or dist_sql
            if dist_sql:
                try:
                    con = get_conn(owner)
                    dist_rows = normalize_rows(fetch(con, dist_sql))
                    con.rollback()
                    tested = True
                    if pred_rows is not None and pred_rows == dist_rows:
                        confirmed = True
                except Exception:
                    try:
                        get_conn(owner).rollback()
                    except Exception:
                        pass

            # Criterion (b): live D' NULL injection (only for inject_single_null).
            if not confirmed and action == "inject_single_null":
                table = d_prime.get("table")
                column = d_prime.get("column")
                gold_sql = m.get("gold_sql") or e.get("gold_sql")
                if table and column and gold_sql:
                    con = get_conn(owner)
                    try:
                        injected = inject_null(con, table, column)
                        if injected:
                            tested = True
                            gold_dprime_rows = normalize_rows(fetch(con, gold_sql))
                            try:
                                pred_dprime_rows = normalize_rows(fetch(con, pred_sql))
                            except Exception:
                                pred_dprime_rows = None
                            if pred_dprime_rows is not None and pred_dprime_rows != gold_dprime_rows:
                                confirmed = True
                    except Exception:
                        pass
                    finally:
                        con.rollback()  # always discard the injected NULL

            if not tested:
                overall["untested"] += 1
                per_model[model_name]["untested"] += 1
                per_pattern[pat]["untested"] += 1

            if confirmed:
                overall["sd_confirmed"] += 1
                per_model[model_name]["sd_confirmed"] += 1
                per_pattern[pat]["sd_confirmed"] += 1

            detail.append({
                "question_id": qid, "model": model_name, "pattern": pat,
                "ex": True, "tested": tested, "confirmed_sd": confirmed,
            })

    for c in conns.values():
        try:
            c.close()
        except Exception:
            pass

    def rate(d):
        return round(100.0 * d["sd_confirmed"] / d["ex_pass"], 1) if d["ex_pass"] else None

    print("=== Overall (pooled across GPT-4o / Claude / Gemini) ===")
    print(json.dumps({**overall, "confirmed_sd_rate_pct": rate(overall)}, indent=2))
    print("\n=== Per model ===")
    for m, d in per_model.items():
        print(m, json.dumps({**d, "confirmed_sd_rate_pct": rate(d)}))
    print("\n=== Per pattern ===")
    for p, d in per_pattern.items():
        print(p, json.dumps({**d, "confirmed_sd_rate_pct": rate(d)}))

    out = {
        "overall": {**overall, "confirmed_sd_rate_pct": rate(overall)},
        "per_model": {m: {**d, "confirmed_sd_rate_pct": rate(d)} for m, d in per_model.items()},
        "per_pattern": {p: {**d, "confirmed_sd_rate_pct": rate(d)} for p, d in per_pattern.items()},
        "detail": detail,
    }
    out_path = ROOT / "experiments" / "results" / "trap_manifest_rerun_postgres.json"
    out_path.write_text(json.dumps(out, indent=2))
    print(f"\nwrote {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
