#!/usr/bin/env python3
"""
Verification Suite tier evaluation: gold SQL + NL2SQL API comparison with EM / EX / SR / SD.

  EM — exact match (normalized SQL string vs gold)
  EX — execution match (order-independent result set equality)
  SR — semantic recall (every gold row appears in prediction; catches over-filtering)
  SD — silent divergence (EX pass but SR fail, or EX pass with different SQL — EM fail)

Usage:
  # Gold-only sanity check
  python run_esq_tier1_evaluation.py --run-mode gold

  # Full compare (requires sql-learn-server.js + LLM in .env)
  python run_esq_tier1_evaluation.py --run-mode compare

  python run_esq_tier1_evaluation.py --run-mode compare --max-questions 5 --question-ids t1a-001,t1a-003
  python run_esq_tier1_evaluation.py --tier 2 --run-mode gold --expect-check

  # Cross-dialect: run against PostgreSQL with standard (non-Oracle) prompt
  python run_esq_tier1_evaluation.py --tier 1 --engine postgres --dialect standard \\
      --llm-provider local --llm-model qwen2.5:7b-instruct --prompt-condition schema_linked

  Note: pg_gold_sql fields must exist in question files.
  Run experiments/translate_gold_to_pg.py first if they are missing.
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import re
import subprocess
import sys
import time
from collections import Counter
from datetime import datetime
from pathlib import Path

import requests

try:
    from dotenv import load_dotenv
    load_dotenv(Path(__file__).parent.parent / ".env")
    load_dotenv(Path(__file__).parent.parent / ".env.local", override=True)
except ImportError:
    pass

SCRIPT_DIR = Path(__file__).parent
PROJECT_ROOT = SCRIPT_DIR.parent
QUESTIONS_DIR = PROJECT_ROOT / "schemas" / "questions"
RESULTS_DIR = SCRIPT_DIR / "results"
HTTP_SERVER_JS = PROJECT_ROOT / "sql-learn-server.js"
RESULTS_DIR.mkdir(exist_ok=True)

def tier_files(tier: int):
    return (
        QUESTIONS_DIR / f"tier{tier}_questions.json",
        QUESTIONS_DIR / f"tier{tier}_schema_hints.json",
    )

HERE_MAPS_QUESTIONS = QUESTIONS_DIR / "here_maps_questions.json"
HERE_MAPS_HINTS = QUESTIONS_DIR / "here_maps_schema_hints.json"

sys.path.insert(0, str(PROJECT_ROOT / "schemas" / "seed"))
from dbio import open_db  # noqa: E402

sys.path.insert(0, str(SCRIPT_DIR))
from esq_metrics import compare_results, normalize_rows  # noqa: E402
from esq_llm_client import DirectLLMClient  # noqa: E402

def expected_scalars_for(qs):
    out = {}
    for q in qs:
        if "expected_scalar" in q:
            out[q["id"]] = q["expected_scalar"]
    return out


class SchemaDB:
    """Execute SQL against a schema on any supported engine (oracle/postgres/mysql)."""

    def __init__(self, owner: str, engine: str = "oracle"):
        self.owner = owner
        self.engine = engine
        self.db = open_db(engine, owner)

    def execute(self, sql: str):
        try:
            cur = self.db.con.cursor()
            t0 = time.perf_counter()
            cur.execute(sql.strip().rstrip(";"))
            rows = cur.fetchall()
            latency_ms = (time.perf_counter() - t0) * 1000
            return rows, latency_ms, None
        except Exception as exc:
            # PostgreSQL aborts the entire transaction on error; rollback so
            # subsequent queries in the same connection can still execute.
            try:
                self.db.con.rollback()
            except Exception:
                pass
            return None, None, str(exc)

    def close(self):
        self.db.close()


class MCPClient:
    def __init__(self, url: str, schema_hints: dict):
        self.url = url.rstrip("/")
        self.schema_hints = schema_hints

    def health(self) -> bool:
        try:
            return requests.get(f"{self.url}/health", timeout=5).status_code == 200
        except Exception:
            return False

    def get_health(self):
        try:
            r = requests.get(f"{self.url}/health", timeout=5)
            if r.status_code == 200:
                return r.json(), None
            return None, f"HTTP {r.status_code}"
        except Exception as exc:
            return None, str(exc)

    def generate_sql(self, question: str, schema_owner: str, mode: str = "llm", prompt_condition: str = "schema_linked"):
        schema_context = ""
        if prompt_condition == "schema_linked":
            schema_context = self.schema_hints.get(schema_owner, "")
        body = {"question": question, "mode": mode, "schema_context": schema_context}
        delay = 5.0
        for attempt in range(6):
            try:
                r = requests.post(f"{self.url}/generate-sql", json=body, timeout=120)
                if r.status_code == 200:
                    data = r.json()
                    return data.get("generated_sql"), None
                payload = r.json() if r.content else {}
                err = payload.get("error", f"HTTP {r.status_code}")
                if "rate" in err.lower() or r.status_code in (429, 503):
                    if attempt < 5:
                        time.sleep(delay)
                        delay = min(delay * 2, 60)
                        continue
                return None, err
            except Exception as exc:
                if attempt < 5:
                    time.sleep(delay)
                    delay = min(delay * 2, 60)
                    continue
                return None, str(exc)
        return None, "Rate limited (max retries exceeded)"


def load_schema_hints(hints_file: Path):
    with open(hints_file, encoding="utf-8") as f:
        return json.load(f)


def validate_schema_hints(qs, schema_hints: dict, prompt_condition: str, hints_file: Path) -> dict:
    """Ensure every question schema has a non-empty hint when schema-linked."""
    owners = sorted({q["schema"] for q in qs})
    meta = {}
    if prompt_condition not in ("schema_linked", "few_shot", "dail_sql", "din_sql", "drl_b1", "drl_b2", "drl_b3"):
        return meta
    missing, empty = [], []
    for owner in owners:
        hint = schema_hints.get(owner, "")
        chars = len(str(hint).strip())
        meta[owner] = {"chars": chars, "present": chars > 0}
        if owner not in schema_hints:
            missing.append(owner)
        elif chars == 0:
            empty.append(owner)
    print("\n── Schema hints (injected into every model prompt) ──")
    for owner in owners:
        chars = meta[owner]["chars"]
        print(f"  {owner:<20} {chars:>5} chars  {'OK' if chars else 'EMPTY'}")
    if missing or empty:
        bad = missing + empty
        sys.exit(
            f"Schema hints incomplete in {hints_file}: "
            f"missing={missing or 'none'}, empty={empty or 'none'} "
            f"for schemas {bad}. All models require schema_linked hints."
        )
    return meta


def load_questions(questions_file: Path, schema=None, category=None, complexity=None, question_ids=None):
    with open(questions_file, encoding="utf-8") as f:
        payload = json.load(f)
    qs = payload["questions"]
    if schema:
        qs = [q for q in qs if q["schema"] == schema]
    if category:
        qs = [q for q in qs if q["category"] == category]
    if complexity:
        qs = [q for q in qs if q.get("complexity") == complexity]
    if question_ids:
        ids = set(question_ids)
        qs = [q for q in qs if q["id"] in ids]
    return payload, qs


def parse_question_ids(raw: str) -> list[str]:
    if not raw.strip():
        return []
    return [x.strip() for x in raw.split(",") if x.strip()]


def _restart_mcp_server(mcp_url: str, llm_model: str | None = None):
    try:
        port = int(mcp_url.split(":")[-1].rstrip("/").split("/")[0] or "3000")
    except (ValueError, IndexError):
        port = 3000
    if platform.system() != "Windows":
        subprocess.run(["pkill", "-f", "sql-learn-server.js"], capture_output=True, timeout=5)
    time.sleep(3)
    env = os.environ.copy()
    if llm_model:
        env["LLM_MODEL"] = llm_model
        # Prevent .env.local from overriding the eval harness model choice.
        env.pop("DOTENV_CONFIG_PATH", None)
    subprocess.Popen(
        ["node", str(HTTP_SERVER_JS)],
        cwd=str(PROJECT_ROOT),
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        start_new_session=True,
    )
    for _ in range(20):
        time.sleep(1)
        try:
            if requests.get(f"http://localhost:{port}/health", timeout=2).status_code == 200:
                return True, None
        except Exception:
            pass
    return False, "MCP server did not become healthy within 20s"


def _gold_sql_for(q: dict, engine: str) -> str:
    """Return the appropriate gold SQL for the target engine.

    - oracle:   uses gold_sql (Oracle dialect)
    - postgres: uses pg_gold_sql if available and not pg_skip
    - sqlite:   uses sqlite_gold_sql if available and not sqlite_skip
    - mysql:    uses mysql_gold_sql if available and not mysql_skip
    Falls back to gold_sql if the dialect-specific field is missing.
    """
    if engine == "postgres":
        if not q.get("pg_skip", False) and q.get("pg_gold_sql"):
            return q["pg_gold_sql"].strip().rstrip(";")
    elif engine == "sqlite":
        if not q.get("sqlite_skip", False) and q.get("sqlite_gold_sql"):
            return q["sqlite_gold_sql"].strip().rstrip(";")
    elif engine == "mysql":
        if not q.get("mysql_skip", False) and q.get("mysql_gold_sql"):
            return q["mysql_gold_sql"].strip().rstrip(";")
    return q["gold_sql"].strip().rstrip(";")


def run_gold_phase(qs, dbs: dict, expect_check: bool, expected_scalars: dict,
                   engine: str = "oracle"):
    results = []
    for q in qs:
        schema = q["schema"]
        sql = _gold_sql_for(q, engine)
        rows, latency_ms, err = dbs[schema].execute(sql)
        ok = err is None
        if expect_check and ok and q["id"] in expected_scalars:
            want = expected_scalars[q["id"]]
            if not rows or len(rows) != 1 or len(rows[0]) != 1 or rows[0][0] != want:
                ok = False
                err = f"scalar mismatch got={rows!r} want={want}"
        results.append({
            "id": q["id"], "schema": schema, "category": q["category"],
            "complexity": q.get("complexity", ""), "question": q["question"],
            "gold_sql": sql, "phase": "gold", "success": ok,
            "row_count": len(rows) if rows else 0, "latency_ms": latency_ms, "error": err,
            "rows": normalize_rows(rows) if rows is not None else None,
        })
    return results


def run_model_phase(qs, generator, dbs: dict, gold_by_id: dict, prompt_condition: str = "schema_linked",
                    engine: str = "oracle"):
    results = []
    for q in qs:
        qid = q["id"]
        schema = q["schema"]
        gold = gold_by_id.get(qid, {})
        gold_sql = _gold_sql_for(q, engine)
        gold_rows = gold.get("rows")

        middleware_meta: dict = {}
        if hasattr(generator, "generate_sql") and isinstance(generator, DirectLLMClient):
            generator.question_id = qid
            gen_sql, gen_err, middleware_meta = generator.generate_sql(q["question"], schema, prompt_condition)
            time.sleep(1.2)
        else:
            gen_sql, gen_err = generator.generate_sql(q["question"], schema, prompt_condition=prompt_condition)
        if not gen_sql:
            results.append({
                "id": qid, "schema": schema, "category": q["category"],
                "complexity": q.get("complexity", ""), "question": q["question"],
                "gold_sql": gold_sql, "pred_sql": None, "phase": "model",
                "generated": False, "executed": False, "error": gen_err,
                "em": False, "ex": False, "sr": False, "sd": False,
                **middleware_meta,
            })
            print(f"  ✗ {qid} generate fail: {str(gen_err)[:80]}")
            continue

        rows, latency_ms, exec_err = dbs[schema].execute(gen_sql)
        executed = exec_err is None
        metrics = compare_results(gold_sql, gen_sql, gold_rows, rows, executed)

        row = {
            "id": qid, "schema": schema, "category": q["category"],
            "complexity": q.get("complexity", ""), "question": q["question"],
            "gold_sql": gold_sql, "pred_sql": gen_sql, "phase": "model",
            "generated": True, "executed": executed,
            "row_count": len(rows) if rows else 0,
            "latency_ms": latency_ms, "error": exec_err,
            "rows": normalize_rows(rows) if rows is not None else None,
            **middleware_meta,
            **metrics,
        }
        results.append(row)

        tag = "✓" if metrics["ex"] else ("◇" if metrics.get("ex_proj") else ("◆" if executed else "✗"))
        print(f"  {tag} {qid} EM={metrics['em']} EX={metrics['ex']} EXp={metrics.get('ex_proj')} SR={metrics['sr']} SD={metrics['sd']}"
              + (f" | {str(exec_err)[:50]}" if exec_err else ""))
    return results


def rate(results, key: str, executed_only: bool = True):
    pool = [r for r in results if r.get("executed")] if executed_only else results
    if not pool:
        return {"n": 0, "total": 0, "pct": 0.0}
    n = sum(1 for r in pool if r.get(key))
    return {"n": n, "total": len(pool), "pct": 100.0 * n / len(pool)}


def summarize(model_results, payload):
    total = len(model_results)
    if not total:
        print("No model results.")
        return {}

    summary = {
        "tier": payload["tier"],
        "total": total,
        "em": rate(model_results, "em", executed_only=False),
        "ex": rate(model_results, "ex"),
        "ex_proj": rate(model_results, "ex_proj"),
        "sr": rate(model_results, "sr"),
        "sd": rate(model_results, "sd"),
        "generated": sum(1 for r in model_results if r.get("generated")),
        "executed": sum(1 for r in model_results if r.get("executed")),
    }
    by_cat = {}
    cats = payload.get("spider_categories") or sorted({r["category"] for r in model_results})
    for cat in cats:
        cat_rows = [r for r in model_results if r["category"] == cat]
        if cat_rows:
            by_cat[cat] = {
                "ex": rate(cat_rows, "ex"),
                "sr": rate(cat_rows, "sr"),
                "sd": rate(cat_rows, "sd"),
            }
    summary["by_category"] = by_cat

    print(f"\n── Verification Suite Tier-{summary.get('tier', '?')} metrics (model vs gold) ──")
    print(f"  Generated : {summary['generated']}/{total}")
    print(f"  Executed  : {summary['executed']}/{total}")
    g = summary["generated"] or 1
    print(f"  EM        : {summary['em']['n']}/{g} ({summary['em']['pct']:.1f}%)")
    ex = summary["ex"]
    print(f"  EX        : {ex['n']}/{ex['total']} ({ex['pct']:.1f}%)")
    xp = summary.get("ex_proj", rate(model_results, "ex_proj"))
    print(f"  EX_proj   : {xp['n']}/{xp['total']} ({xp['pct']:.1f}%)  [EX ignoring extra columns]")
    sr = summary["sr"]
    print(f"  SR        : {sr['n']}/{sr['total']} ({sr['pct']:.1f}%)")
    sd = summary["sd"]
    print(f"  SD        : {sd['n']}/{sd['total']} ({sd['pct']:.1f}%)  [EX∧(¬SR∨¬EM)]")
    print("\n  By category (EX / SR / SD %):")
    for cat, stats in sorted(by_cat.items()):
        print(f"    {cat:<16} EX={stats['ex']['pct']:5.1f}  SR={stats['sr']['pct']:5.1f}  SD={stats['sd']['pct']:5.1f}")
    return summary


def main():
    ap = argparse.ArgumentParser(description="Verification Suite tier evaluation (EM/EX/SR/SD)")
    ap.add_argument("--tier", type=int, choices=[1, 2, 3], default=1)
    ap.add_argument("--questions-file", type=Path, help="Override questions JSON (e.g. here_maps_questions.json)")
    ap.add_argument("--hints-file", type=Path, help="Override schema hints JSON")
    ap.add_argument("--run-mode", choices=["gold", "model", "compare"], default="compare")
    ap.add_argument("--schema", help="Filter to one schema owner (e.g. SALES_ORDER)")
    ap.add_argument("--category")
    ap.add_argument("--complexity", choices=["simple", "medium", "hard"],
                    help="Filter to one complexity level (simple/medium/hard)")
    ap.add_argument("--question-ids", default="", help="Comma-separated ids, e.g. t1a-001,t1b-003")
    ap.add_argument("--max-questions", type=int)
    ap.add_argument("--expect-check", action="store_true")
    ap.add_argument("--mcp-url", default=os.getenv("MCP_URL", "http://localhost:3000"))
    ap.add_argument("--restart-mcp", action="store_true", help="Restart sql-learn-server before model phase")
    ap.add_argument("--llm-model", default=os.getenv("LLM_MODEL", os.getenv("LOCAL_LLM_MODEL", "qwen2.5:7b-instruct")),
                    help="Model name for MCP or the local token-gated endpoint")
    ap.add_argument("--llm-provider", choices=["mcp", "local", "ollama"], default="mcp",
                    help="mcp=sql-learn-server; local/ollama use LOCAL_LLM_* via esq_llm_client")
    ap.add_argument("--prompt-condition",
                    choices=["schema_linked", "zero_shot", "few_shot", "dail_sql", "din_sql",
                             "drl_b1", "drl_b2", "drl_b3"],
                    default="schema_linked",
                    help="schema_linked | drl_b1/b2/b3 (middleware ablation) | few_shot | dail_sql | din_sql")
    # Cross-dialect flags
    ap.add_argument("--engine", choices=["oracle", "postgres", "mysql", "sqlite"], default="oracle",
                    help="Execution backend (default: oracle). "
                         "For postgres/sqlite: translated gold SQL fields must exist. "
                         "Run experiments/translate_gold_to_pg.py and schemas/seed/seed_sqlite.py first.")
    ap.add_argument("--dialect", choices=["oracle", "standard", "sqlite", "postgres", "mysql"], default=None,
                    help="SQL dialect injected into LLM system prompt. "
                         "Defaults to 'oracle' when --engine oracle, 'standard' for postgres/mysql, "
                         "'sqlite' for --engine sqlite, 'mysql' for --engine mysql.")
    ap.add_argument("--skip-pg-skip", action="store_true", default=True,
                    help="When --engine postgres/sqlite: skip CONNECT BY questions. Default: True.")
    ap.add_argument("--out", type=Path)
    args = ap.parse_args()

    # Default dialect follows engine unless explicitly overridden
    if args.dialect is None:
        if args.engine == "oracle":
            args.dialect = "oracle"
        elif args.engine == "sqlite":
            args.dialect = "sqlite"
        elif args.engine == "mysql":
            args.dialect = "mysql"
        else:
            args.dialect = "standard"

    q_file = args.questions_file or tier_files(args.tier)[0]
    h_file = args.hints_file or tier_files(args.tier)[1]
    qids = parse_question_ids(args.question_ids)
    payload, qs = load_questions(q_file, args.schema, args.category, args.complexity, qids or None)
    if args.max_questions:
        qs = qs[: args.max_questions]
    expected_scalars = expected_scalars_for(qs)

    # For non-Oracle engines: filter out questions that have no translated gold
    if args.engine != "oracle" and args.skip_pg_skip:
        if args.engine == "sqlite":
            skip_field = "sqlite_skip"
        elif args.engine == "mysql":
            skip_field = "mysql_skip"
        else:
            skip_field = "pg_skip"
        before = len(qs)
        qs = [q for q in qs if not q.get(skip_field, False)]
        skipped = before - len(qs)
        if skipped:
            print(f"  [cross-dialect] Skipped {skipped} questions ({skip_field}=True); "
                  f"{len(qs)} questions remain.")

    print(f"Verification Suite Tier {payload.get('tier', '?')} v{payload.get('version', '?')} — {len(qs)} questions — "
          f"mode={args.run_mode} — engine={args.engine} — dialect={args.dialect} — "
          f"provider={args.llm_provider} — model={args.llm_model} — prompt={args.prompt_condition}")

    schema_hints = load_schema_hints(h_file)
    schema_hint_meta = validate_schema_hints(qs, schema_hints, args.prompt_condition, h_file)
    owners = sorted({q["schema"] for q in qs})
    dbs = {o: SchemaDB(o, engine=args.engine) for o in owners}

    gold_results = []
    model_results = []

    try:
        if args.run_mode in ("gold", "compare"):
            print("\n── Gold SQL phase ──")
            gold_results = run_gold_phase(qs, dbs, args.expect_check, expected_scalars,
                                          engine=args.engine)
            ok = sum(1 for r in gold_results if r["success"])
            print(f"  Gold: {ok}/{len(gold_results)} executed OK")

        if args.run_mode in ("model", "compare"):
            use_mcp = args.llm_provider == "mcp"
            if use_mcp:
                if args.restart_mcp:
                    print("\n── Restarting MCP server ──")
                    ok, err = _restart_mcp_server(args.mcp_url, args.llm_model)
                    if not ok:
                        sys.exit(f"MCP restart failed: {err}")
                generator = MCPClient(args.mcp_url, schema_hints)
                health, err = generator.get_health()
                if err or not health:
                    sys.exit(f"MCP not reachable at {args.mcp_url}: {err}")
                if not health.get("llm_enabled"):
                    print("WARNING: LLM disabled in MCP health — model phase may fail.")
                mcp_model = health.get("llm_model") or health.get("config", {}).get("llm_model")
                if mcp_model:
                    print(f"  MCP LLM model: {mcp_model}")
            else:
                generator = DirectLLMClient(args.llm_provider, args.llm_model, schema_hints,
                                            dialect=args.dialect)
            cond_label = {
                "schema_linked": "schema hints",
                "zero_shot": "zero-shot",
                "few_shot": "5-shot demos (DAIL-style)",
                "dail_sql": "DAIL-SQL dynamic demos (Tier-1 pool)",
                "din_sql": "DIN-SQL 2-step decomposition",
            }.get(args.prompt_condition, args.prompt_condition)
            print(f"\n── Model phase ({args.llm_provider}/{args.llm_model}, {cond_label}) ──")
            gold_by_id = {r["id"]: r for r in gold_results}
            if not gold_by_id and args.run_mode == "model":
                gold_results = run_gold_phase(qs, dbs, False, expected_scalars)
                gold_by_id = {r["id"]: r for r in gold_results}
            model_results = run_model_phase(qs, generator, dbs, gold_by_id, args.prompt_condition,
                                            engine=args.engine)

        summary = summarize(model_results, payload) if model_results else {}

        model_slug = re.sub(r"[^a-zA-Z0-9]+", "_", args.llm_model).strip("_")
        cond_slug = args.prompt_condition
        prov_slug = args.llm_provider
        eng_slug = args.engine if args.engine != "oracle" else ""
        eng_suffix = f"_{args.engine}" if args.engine != "oracle" else ""
        out = args.out or RESULTS_DIR / (
            f"esq_tier{args.tier}_{prov_slug}_{model_slug}_{cond_slug}{eng_suffix}_{args.run_mode}_"
            f"{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
        )
        with open(out, "w", encoding="utf-8") as f:
            json.dump({
                "benchmark": "Verification Suite",
                "tier": payload["tier"],
                "questions_file": str(q_file),
                "engine": args.engine,
                "dialect": args.dialect,
                "llm_provider": args.llm_provider,
                "llm_model": args.llm_model,
                "prompt_condition": args.prompt_condition,
                "schema_hints_file": str(h_file),
                "schema_hint_meta": schema_hint_meta,
                "run_mode": args.run_mode,
                "timestamp": datetime.now().isoformat(),
                "summary": summary,
                "gold_results": gold_results,
                "model_results": model_results,
            }, f, indent=2, default=str)
        print(f"\nResults: {out}")
    finally:
        for db in dbs.values():
            db.close()


if __name__ == "__main__":
    main()
