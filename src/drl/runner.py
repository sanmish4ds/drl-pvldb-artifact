"""Paired 7-setup runner (B0, B1, LEX, B2, B2NH, ORACLE, B3) over a pluggable backend.

Protocol
  * One prompt template (prompts.build_prompt); setups differ ONLY in the schema block.
  * Round 1: one request per (question, setup) for B0/B1/LEX/B2/B2NH/ORACLE.
    B3 reuses B2's raw response verbatim as its first attempt, so B2 vs B3 isolates middleware.
  * Every raw response is appended to a frozen JSONL (with prompt digest) BEFORE extraction.
  * B3: admission -> typing -> NULL policy (identity default) -> re-admission -> plan gate
    (advisory default) -> read-only execution; on rejection up to `max_repairs` repair turns.
  * Baselines run extracted SQL under DB READ ONLY + statement timeout (no middleware).
Per-request outcome (mutually exclusive):
  unparseable | rejected | rewrite_failure | exec_error | delivered_incorrect | delivered_correct
plus flags: repaired, invalid_column, invalid_table, and token / route metrics.
"""
from __future__ import annotations

import json
import re
import time
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Callable

from .admission import execute_readonly, extract_sql
from .backends import Backend, GenRequest, GenResponse
from .diagnostics import ex_match, rows_equal, topk_tie_spec
from .null_policy import NullPolicy
from .pipeline import process_candidate
from .prompts import TEMPLATE_VERSION, build_prompt, repair_turn
from .routers import BM25Tables, build_contexts, ntok, route_metrics

BASE_SETUPS = ("B0", "B1", "LEX", "B2", "B2NH", "ORACLE")
ALL_SETUPS = BASE_SETUPS + ("B3",)
OUTCOMES = ("unparseable", "rejected", "rewrite_failure", "exec_error", "delivered_incorrect", "delivered_correct")

_INVALID_COL = re.compile(r"(UndefinedColumn|column .* does not exist|Unknown column|\b1054\b|42703|unknown column|column not in scope|unresolved column|Column .* could not be resolved)", re.I)
_INVALID_TAB = re.compile(r"(UndefinedTable|relation .* does not exist|doesn't exist|\b1146\b|42P01)", re.I)


def cid(qid: str, setup: str, k: int = 0) -> str:
    base = re.sub(r"[^A-Za-z0-9_-]", "_", f"{qid}__{setup}" + (f"__r{k}" if k else ""))
    return base[:64]


@dataclass
class Question:
    id: str
    schema: str            # owner name, e.g. SALES_ORDER
    question: str
    gold_sql: str
    category: str = ""
    evidence: str | None = None


@dataclass
class SchemaInfo:
    tables: dict
    graph: object
    hint_text: str | None
    hints_for_boost: dict | None
    hot_tables: set = field(default_factory=set)
    bm25: BM25Tables | None = None


@dataclass
class RunConfig:
    dialect: str = "postgres"
    timeout_ms: int = 5000
    max_repairs: int = 1
    plan_gate: str = "advisory"
    min_est_rows: float | None = None
    policy: NullPolicy = NullPolicy()
    max_tokens: int = 1024
    setups: tuple = ALL_SETUPS


def classify_error(msg: str | None) -> dict:
    m = msg or ""
    return {"invalid_column": bool(_INVALID_COL.search(m)), "invalid_table": bool(_INVALID_TAB.search(m))}


def _run_sql(conn, sql, dialect, timeout_ms, check_functions=False):
    """Baseline/gold execution: read-only txn + timeout + DDL/DML AST block; NO function allowlist
    (the allowlist is DRL middleware and applies to B3 only)."""
    try:
        return execute_readonly(conn, sql, dialect, timeout_ms, check_functions=check_functions), None
    except Exception as e:  # noqa: BLE001
        try:
            conn.rollback()
        except Exception:  # noqa: BLE001
            pass
        return None, f"{type(e).__name__}: {e}"


class FrozenLog:
    """Append-only raw-response store; written before any cleaning/extraction."""

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def append(self, req: GenRequest, resp: GenResponse, extra: dict):
        rec = {"custom_id": resp.custom_id, "prompt_sha256": req.digest(), "template": TEMPLATE_VERSION,
               "backend": resp.backend, "model": resp.model, "raw_text": resp.raw_text, "error": resp.error,
               "input_tokens": resp.input_tokens, "output_tokens": resp.output_tokens,
               "stop_reason": resp.stop_reason, "frozen_at": time.time(), **extra}
        with self.path.open("a") as f:
            f.write(json.dumps(rec, default=str) + "\n")


def make_request(q: Question, setup: str, ctx: str, cfg: RunConfig) -> GenRequest:
    p = build_prompt(q.question, ctx, cfg.dialect, q.evidence)
    return GenRequest(cid(q.id, setup), p["system"], [{"role": "user", "content": p["user"]}], cfg.max_tokens,
                      meta={"qid": q.id, "setup": setup, "gold_sql": q.gold_sql, "schema_block": ctx,
                            "o200k_input": ntok(p["system"]) + ntok(p["user"])})


def build_round1(questions: list[Question], schemas: dict[str, SchemaInfo], cfg: RunConfig):
    reqs, ctxs = [], {}
    for q in questions:
        si = schemas[q.schema]
        c = build_contexts(q.question, q.gold_sql, si.tables, si.graph, si.hint_text, si.hints_for_boost,
                           si.bm25, cfg.dialect)
        ctxs[q.id] = c
        for s in BASE_SETUPS:
            if s in cfg.setups and s in c:
                reqs.append(make_request(q, s, c[s], cfg))
    return reqs, ctxs


def run_paired(questions: list[Question], schemas: dict[str, SchemaInfo], backend: Backend,
               connect: Callable[[str], object], cfg: RunConfig, out_dir: str | Path) -> dict:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    log = FrozenLog(out / "raw_responses.jsonl")
    reqs, ctxs = build_round1(questions, schemas, cfg)
    by_id = {r.custom_id: r for r in reqs}
    resps = {}
    for resp in backend.generate(reqs):                 # freeze FIRST
        log.append(by_id[resp.custom_id], resp, {"round": 1})
        resps[resp.custom_id] = resp

    conns: dict[str, object] = {}
    def conn(s):
        if s not in conns:
            conns[s] = connect(s)
        return conns[s]
    records = []
    gold_rows = {}
    tie_specs = {}
    for q in questions:
        g, gerr = _run_sql(conn(q.schema), q.gold_sql, cfg.dialect, cfg.timeout_ms)
        gold_rows[q.id] = g
        spec = None
        if g is not None:
            spec = topk_tie_spec(q.gold_sql, lambda x, c=conn(q.schema): _run_sql(c, x, cfg.dialect, 20000)[0], cfg.dialect)
        tie_specs[q.id] = spec
        si = schemas[q.schema]
        for s in BASE_SETUPS:
            if s not in cfg.setups or cid(q.id, s) not in resps:
                continue
            r = resps[cid(q.id, s)]
            if r.error == "pending":
                continue
            rec = _base_record(q, s, ctxs[q.id][s], r, by_id[r.custom_id], si, cfg)
            if gerr:
                rec.update(outcome="gold_error", error=gerr)
            else:
                sql = extract_sql(r.raw_text, cfg.dialect, check_functions=False) if r.raw_text else None
                rec["pred_sql"] = sql
                if sql is None:
                    rec["outcome"] = "unparseable"
                else:
                    rows, err = _run_sql(conn(q.schema), sql, cfg.dialect, cfg.timeout_ms)
                    rec.update(classify_error(err))
                    rec["error"] = err
                    rec["outcome"] = ("exec_error" if rows is None else
                                      "delivered_correct" if ex_match(rows, g, spec) else "delivered_incorrect")
                    rec["gold_topk_tie"] = spec is not None
                    rec["tie_tolerant_used"] = rows is not None and not rows_equal(rows, g) and ex_match(rows, g, spec)
            records.append(rec)

    if "B3" in cfg.setups:
        records += _run_b3(questions, schemas, backend, conn, cfg, ctxs, resps, by_id, gold_rows, log, tie_specs)

    for c in conns.values():
        try:
            c.close()
        except Exception:  # noqa: BLE001
            pass
    with (out / "records.jsonl").open("w") as f:
        for rec in records:
            f.write(json.dumps(rec, default=str) + "\n")
    summary = summarize(records)
    (out / "summary.json").write_text(json.dumps(summary, indent=2))
    return summary


def _base_record(q, setup, ctx, resp, req, si, cfg):
    rm = route_metrics(ctx, q.gold_sql, si.graph, cfg.dialect)
    return {"qid": q.id, "schema": q.schema, "setup": setup, "category": q.category,
            "input_tokens_api": resp.input_tokens, "output_tokens_api": resp.output_tokens,
            "input_tokens_o200k": req.meta["o200k_input"], "context_tokens_o200k": ntok(ctx),
            "route": {k: v for k, v in asdict(rm).items() if k != "visible"}, "n_visible": len(rm.visible),
            "repaired": False, "n_repairs": 0, "invalid_column": False, "invalid_table": False,
            "backend_error": resp.error}


def _b3_attempt(conn, raw, q, si, cfg):
    # extraction only (single block, read-only parse); the allowlist/typing/plan gate run in process_candidate
    sql = extract_sql(raw, cfg.dialect, check_functions=False) if raw else None
    if sql is None:
        return {"stage": "unparseable", "reason": "no single admissible SQL statement in response", "res": None, "sql": None}
    res = process_candidate(conn, sql, si.tables, si.hot_tables, cfg.dialect, cfg.policy, cfg.timeout_ms,
                            True, plan_gate=cfg.plan_gate, min_est_rows=cfg.min_est_rows)
    if res.get("executed"):
        stage = "executed"
    elif res.get("rewrite_failure"):
        stage = "rewrite_failure"
    elif str(res.get("reason", "")).startswith("DB error"):
        stage = "exec_error"
    else:
        stage = "rejected"
    return {"stage": stage, "reason": res.get("reason"), "res": res, "sql": sql}


def _run_b3(questions, schemas, backend, conn, cfg, ctxs, resps, by_id, gold_rows, log, tie_specs=None):
    tie_specs = tie_specs or {}
    state = {}
    for q in questions:
        k = cid(q.id, "B2")
        if k not in resps or resps[k].error == "pending":
            continue
        si = schemas[q.schema]
        att = _b3_attempt(conn(q.schema), resps[k].raw_text, q, si, cfg)
        rec = _base_record(q, "B3", ctxs[q.id]["B3"], resps[k], by_id[k], si, cfg)
        rec["attempts"] = [{"stage": att["stage"], "reason": att["reason"]}]
        rec["initial_stage"] = att["stage"]
        msgs = list(by_id[k].messages) + [{"role": "assistant", "content": resps[k].raw_text or ""}]
        state[q.id] = (q, rec, att, msgs, by_id[k])
    for rnd in range(1, cfg.max_repairs + 1):
        todo = [(qid, st) for qid, st in state.items() if st[2]["stage"] != "executed"]
        if not todo:
            break
        rreqs = {}
        for qid, (q, rec, att, msgs, base) in todo:
            m = msgs + [{"role": "user", "content": repair_turn(att["reason"])}]
            rreqs[qid] = GenRequest(cid(qid, "B3", rnd), base.system, m, cfg.max_tokens,
                                    meta={**base.meta, "setup": "B3", "repair_round": rnd})
        rmap = {r.custom_id: r for r in rreqs.values()}
        for resp in backend.generate(list(rreqs.values())):
            log.append(rmap[resp.custom_id], resp, {"round": 1 + rnd, "repair_of": resp.custom_id.rsplit("__r", 1)[0]})
            qid = rmap[resp.custom_id].meta["qid"]
            if resp.error == "pending":
                state[qid][1]["repair_pending"] = True
                continue
            q, rec, _, msgs, base = state[qid]
            att = _b3_attempt(conn(q.schema), resp.raw_text, q, schemas[q.schema], cfg)
            rec["attempts"].append({"stage": att["stage"], "reason": att["reason"]})
            rec["n_repairs"] = rnd
            rec["input_tokens_api"] = (rec["input_tokens_api"] or 0) + (resp.input_tokens or 0)
            rec["output_tokens_api"] = (rec["output_tokens_api"] or 0) + (resp.output_tokens or 0)
            msgs = rmap[resp.custom_id].messages + [{"role": "assistant", "content": resp.raw_text or ""}]
            state[qid] = (q, rec, att, msgs, base)
    out = []
    for qid, (q, rec, att, _, _) in state.items():
        res = att["res"] or {}
        err = att["reason"] if att["stage"] in ("exec_error", "rejected") else None
        rec.update(classify_error(err))
        rec["invalid_column_any_attempt"] = any(classify_error(a["reason"])["invalid_column"] for a in rec["attempts"])
        rec["rejected_any_attempt"] = any(a["stage"] == "rejected" for a in rec["attempts"])
        rec["rewrite_failure_any_attempt"] = any(a["stage"] == "rewrite_failure" for a in rec["attempts"])
        rec.update(pred_sql=att["sql"], error=err, plan_verdict=res.get("plan_verdict"),
                   executed_sql=res.get("sql"), executed_sql_source=res.get("executed_sql_source"))
        g = gold_rows[qid]
        if g is None:
            rec["outcome"] = "gold_error"
        elif att["stage"] == "executed":
            spec = tie_specs.get(qid)
            rec["outcome"] = "delivered_correct" if ex_match(res.get("rows"), g, spec) else "delivered_incorrect"
            rec["gold_topk_tie"] = spec is not None
            rec["tie_tolerant_used"] = not rows_equal(res.get("rows"), g) and ex_match(res.get("rows"), g, spec)
            rec["repaired"] = rec["n_repairs"] > 0
        else:
            rec["outcome"] = {"unparseable": "unparseable", "rewrite_failure": "rewrite_failure",
                              "exec_error": "exec_error"}.get(att["stage"], "rejected")
        out.append(rec)
    return out


def summarize(records: list[dict]) -> dict:
    by = defaultdict(list)
    for r in records:
        by[r["setup"]].append(r)
    out = {}
    for s in ALL_SETUPS:
        rs = by.get(s)
        if not rs:
            continue
        n = len(rs)
        oc = Counter(r["outcome"] for r in rs)
        mean = lambda k: sum((r.get(k) or 0) for r in rs) / n  # noqa: E731
        rt = [r["route"] for r in rs]
        out[s] = {
            "n": n, "outcomes": {o: oc.get(o, 0) for o in OUTCOMES + ("gold_error",)},
            "ex": oc.get("delivered_correct", 0) / n,
            "repaired": sum(r["repaired"] for r in rs),
            "repaired_correct": sum(r["repaired"] and r["outcome"] == "delivered_correct" for r in rs),
            "invalid_column": sum(r["invalid_column"] for r in rs),
            "invalid_table": sum(r["invalid_table"] for r in rs),
            "initial_rejected": sum(r.get("initial_stage") == "rejected" for r in rs),
            "initial_unparseable": sum(r.get("initial_stage") == "unparseable" for r in rs),
            "invalid_column_any_attempt": sum(r.get("invalid_column_any_attempt", r["invalid_column"]) for r in rs),
            "mean_input_tokens_api": mean("input_tokens_api"), "mean_output_tokens_api": mean("output_tokens_api"),
            "mean_input_tokens_o200k": mean("input_tokens_o200k"), "mean_context_tokens_o200k": mean("context_tokens_o200k"),
            "route": {
                "gold_table_recall_mean": sum(x["recall"] for x in rt) / n,
                "all_gold_tables": sum(x["covering"] for x in rt) / n,
                "join_cols_retained": (sum(x["join_cols_retained"] for x in rt) / max(1, sum(x["join_cols_total"] for x in rt))),
                "join_safe": sum(x["join_safe"] for x in rt) / n,
                "minimal": sum(x["minimal"] for x in rt) / n,
            },
        }
    return out
