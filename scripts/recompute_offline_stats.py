#!/usr/bin/env python3
"""Offline (no LLM, no DB) recomputation of the context-size and schema-graph statistics.

Re-uses the *legacy router unchanged* (legacy/drl_telemetry_harness.py::prune_context_subgraph)
so that only the MEASUREMENT is corrected (sys.getsizeof -> chars / UTF-8 bytes / tokens).
Also reports mean vs. max FK degree per schema (Theorem 1) and runs the corrected RAST T1/T2
checker on all gold queries as a false-positive sanity check.
Output: results/offline_stats.json
"""
from __future__ import annotations
import importlib.util, json, statistics, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from drl.context import context_stats, serialize_context  # noqa: E402
from drl.rast import check_typing  # noqa: E402
from drl.catalog import load_ddl_file  # noqa: E402

spec = importlib.util.spec_from_file_location("legacy_harness", ROOT / "legacy/drl_telemetry_harness.py")
H = importlib.util.module_from_spec(spec); sys.modules["legacy_harness"] = H; spec.loader.exec_module(H)

IMP = ROOT / "_import/schemas"
SCHEMA_TO_SQL = {"SALES_ORDER": "01_t1a_sales_order.sql", "UNIVERSITY": "02_t1b_university.sql",
                 "PORTFOLIO_MGMT": "03_t2a_portfolio_mgmt.sql", "HEALTHCARE": "04_t2b_healthcare.sql",
                 "CORE_BANKING": "05_t3a_core_banking.sql", "INSURANCE": "06_t3b_insurance.sql"}
TIER = {"SALES_ORDER": 1, "UNIVERSITY": 1, "PORTFOLIO_MGMT": 2, "HEALTHCARE": 2, "CORE_BANKING": 3, "INSURANCE": 3}


def pct(xs, p):
    xs = sorted(xs); k = (len(xs) - 1) * p; f = int(k); c = min(f + 1, len(xs) - 1)
    return xs[f] + (xs[c] - xs[f]) * (k - f)


def summarize(vals):
    return {"mean": round(statistics.mean(vals), 1), "median": pct(vals, .5), "p95": round(pct(vals, .95), 1),
            "min": min(vals), "max": max(vals)}


def main(loader: str = "ast"):
    sg = H.load_schema_graph(IMP / "postgres")
    if loader == "ast":  # replace the regex-parsed catalog (junk columns, self-loops) with the AST catalog
        for src in SCHEMA_TO_SQL.values():
            c = load_ddl_file(IMP / "postgres" / src)
            sg.by_source[src] = c.tables
            sg.source_graphs[src] = c.graph
    hints = {t: json.loads((IMP / f"questions/tier{t}_schema_hints.json").read_text()) for t in (1, 2, 3)}
    qs = json.loads((IMP / "questions/verification_suite_1000.json").read_text())["questions"]
    per = {b: {k: [] for k in ("characters", "utf8_bytes", "tokens", "getsizeof")} for b in ("B0", "B1", "B2")}
    selected_sizes, gold_recall = [], []
    t1_fail, t2_fail, parse_fail, examples = 0, 0, 0, []
    import sqlglot
    from sqlglot import exp
    for q in qs:
        owner = q["schema"]; src = SCHEMA_TO_SQL[owner]
        tables = sg.by_source[src]
        b0 = serialize_context(tables)
        b1 = hints[TIER[owner]].get(owner, "")
        sub = H.SchemaGraph(graph=sg.source_graphs[src], tables=dict(tables), load_ms=0.0)
        sel, _, _ = H.prune_context_subgraph(sub, q["question"], hints[TIER[owner]], max_tables=5)
        b2 = "\n".join(f"{t}({', '.join(tables.get(t, []))})" for t in sel)  # identical to legacy pruned_hint_bytes
        for b, s in (("B0", b0), ("B1", b1), ("B2", b2)):
            st = context_stats(s)
            for k in ("characters", "utf8_bytes", "tokens"):
                per[b][k].append(st[k])
            per[b]["getsizeof"].append(sys.getsizeof(s))
        selected_sizes.append(len(sel))
        gold = q.get("pg_gold_sql") or q["gold_sql"]
        try:
            cte = {c.alias_or_name.lower() for c in sqlglot.parse_one(gold, read="postgres").find_all(exp.CTE)}
            gt = {t.name.lower() for t in sqlglot.parse_one(gold, read="postgres").find_all(exp.Table)} - cte
            gold_recall.append(len(gt & set(sel)) / len(gt) if gt else 1.0)
        except Exception:
            pass
        r = check_typing(gold, tables, "postgres")
        if r.parse_error: parse_fail += 1
        elif not r.t1_ok:
            t1_fail += 1
            if len(examples) < 15: examples.append({"id": q["id"], "err": r.t1_errors[:2]})
        elif not r.t2_ok: t2_fail += 1
    out = {"n_questions": len(qs), "catalog_loader": loader, "tokenizer": "o200k_base (tiktoken)", "contexts": {}}
    for b, d in per.items():
        out["contexts"][b] = {k: summarize(v) for k, v in d.items()}
    m = lambda b, k: statistics.mean(per[b][k])
    out["reductions_mean"] = {k: {"B0->B1": round(100 * (m("B1", k) / m("B0", k) - 1), 1),
                                  "B1->B2": round(100 * (m("B2", k) / m("B1", k) - 1), 1),
                                  "B0->B2": round(100 * (m("B2", k) / m("B0", k) - 1), 1)}
                              for k in ("getsizeof", "characters", "utf8_bytes", "tokens")}
    out["router"] = {"selected_tables": summarize(selected_sizes),
                     "gold_table_recall_mean": round(statistics.mean(gold_recall), 4),
                     "full_recall_fraction": round(sum(r == 1.0 for r in gold_recall) / len(gold_recall), 4),
                     "note": "B2 router uses curated tier hints (hintBoost); hint-free mode still TODO"}
    deg = {}
    for owner, src in SCHEMA_TO_SQL.items():
        g = sg.source_graphs[src]
        ds = [d for _, d in g.degree()]
        hub = max(g.degree(), key=lambda x: x[1])
        deg[owner] = {"tables": len(sg.by_source[src]), "graph_nodes": g.number_of_nodes(),
                      "fk_edges": g.number_of_edges(), "mean_degree": round(statistics.mean(ds), 2),
                      "max_degree": max(ds), "hub": hub[0]}
    out["schema_degree"] = deg
    out["gold_typing_check"] = {"t1_fail": t1_fail, "t2_fail": t2_fail, "parse_fail": parse_fail,
                                "examples": examples}
    (ROOT / f"results/offline_stats_{loader}_loader.json").write_text(json.dumps(out, indent=2))
    print(json.dumps({k: out[k] for k in ("reductions_mean", "router", "schema_degree", "gold_typing_check")}, indent=1))
    print(json.dumps({b: {k: v["mean"] for k, v in d.items()} for b, d in out["contexts"].items()}))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "ast")
