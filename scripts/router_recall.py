#!/usr/bin/env python3
"""$0 router recall: DRL router (hint-free) vs lexical BM25 top-k at the SAME token budget.
  python scripts/router_recall.py bird      # BIRD dev (1,534 q) from _import/data/bird_data
  python scripts/router_recall.py beaver    # needs data/beaver/q_*.parquet + t_*.parquet (gated on HF)
  python scripts/router_recall.py suite     # 1,000-question verification suite (PG DDL)
Writes results/router_recall_<name>.json"""
import os, json
import math
import random
import sys
from collections import defaultdict
from pathlib import Path

import networkx as nx
import sqlglot

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from drl.context import serialize_context  # noqa: E402
from drl.routers import BM25Tables, drl_route, gold_tables, lex_topk_budget, ntok, set_metrics  # noqa: E402


def wilson(k, n, z=1.96):
    if n == 0:
        return (None, None)
    p = k / n
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return ((c - h) / d, (c + h) / d)


def evaluate(items, label, max_tables=5):
    """items: list of dict(db, question, evidence, gold:set, tables:dict, graph)."""
    bm = {}
    rows = []
    for it in items:
        T, G = it["tables"], it["graph"]
        b = bm.setdefault(it["db"], BM25Tables(T))
        full_tok = ntok(serialize_context(T))
        for variant, q in (("q", it["question"]), ("q+evidence", (it["question"] + " " + (it.get("evidence") or "")).strip())):
            drl = drl_route(T, G, q, None, max_tables)
            budget = ntok(serialize_context({t: T[t] for t in drl}))
            lex = lex_topk_budget(b, T, q, budget)
            for router, sel in (("DRL", drl), ("LEX@budget", lex)):
                m = set_metrics(set(sel), it["gold"], G)
                m.update(router=router, variant=variant, db=it["db"], tokens=ntok(serialize_context({t: T[t] for t in sel})),
                         full_tokens=full_tok, n_tables=len(T))
                rows.append(m)
    agg = defaultdict(list)
    for r in rows:
        agg[(r["variant"], r["router"])].append(r)
    out = {"benchmark": label, "n_questions": len(items), "max_tables": max_tables, "results": {}}
    for (v, rname), rs in sorted(agg.items()):
        n = len(rs)
        cov = sum(r["covering"] for r in rs)
        out["results"][f"{v}|{rname}"] = {
            "n": n, "all_gold_recall": cov / n, "all_gold_recall_wilson95": wilson(cov, n),
            "mean_recall": sum(r["recall"] for r in rs) / n, "join_safe": sum(r["join_safe"] for r in rs) / n,
            "minimal": sum(r["minimal"] for r in rs) / n,
            "mean_tokens": sum(r["tokens"] for r in rs) / n, "mean_full_schema_tokens": sum(r["full_tokens"] for r in rs) / n,
            "mean_tables_selected": sum(r["n_selected"] for r in rs) / n}
    # paired comparison of all-gold coverage (exact McNemar, two-sided)
    for v in sorted({r["variant"] for r in rows}):
        d = [r for r in rows if r["variant"] == v and r["router"] == "DRL"]
        l = [r for r in rows if r["variant"] == v and r["router"] == "LEX@budget"]
        b = sum(x["covering"] and not y["covering"] for x, y in zip(d, l))
        c = sum(y["covering"] and not x["covering"] for x, y in zip(d, l))
        n = b + c
        pval = min(1.0, 2 * sum(math.comb(n, k) for k in range(0, min(b, c) + 1)) / 2 ** n) if n else 1.0
        out["results"][f"{v}|paired_DRL_vs_LEX"] = {"drl_only": b, "lex_only": c, "mcnemar_exact_p": pval}
    return out, rows


def bird_items():
    base = ROOT / "_import" / "data" / "bird_data"
    dev = json.loads((base / "dev.json").read_text())
    schemas = {}
    for db in json.loads((base / "dev_tables.json").read_text()):
        names = [t.lower() for t in db["table_names_original"]]
        T = {n: [] for n in names}
        for ti, c in db["column_names_original"]:
            if ti >= 0:
                T[names[ti]].append(c.lower())
        G = nx.Graph()
        G.add_nodes_from(names)
        cols = db["column_names_original"]
        for a, b in db["foreign_keys"]:
            ta, tb = names[cols[a][0]], names[cols[b][0]]
            if ta != tb:
                G.add_edge(ta, tb)
        schemas[db["db_id"]] = (T, G)
    items, bad = [], 0
    for q in dev:
        T, G = schemas[q["db_id"]]
        try:
            g = gold_tables(q["SQL"], "sqlite") & set(T)
        except Exception:  # noqa: BLE001
            bad += 1
            continue
        items.append(dict(db=q["db_id"], question=q["question"], evidence=q.get("evidence"), gold=g, tables=T, graph=G))
    return items, bad


def beaver_items():
    import pandas as pd
    d = ROOT / "data" / "beaver"
    items = []
    fk = d / "fks.json"; FKS = json.loads(fk.read_text()) if fk.exists() else {}
    for split in ("dw", "nova", "neutron"):
        qf, tf = d / f"q_{split}.parquet", d / f"t_{split}.parquet"
        if not (qf.exists() and tf.exists()):
            raise SystemExit(f"BEAVER files missing ({qf.name}/{tf.name}); dataset is gated on Hugging Face")
        tdf = pd.read_parquet(tf)
        schemas = defaultdict(dict)
        for _, r in tdf.iterrows():
            schemas[r["db"]][r["table_name"].lower()] = [c.lower() for c in json.loads(r["column_names"])]
        for _, r in pd.read_parquet(qf).iterrows():
            T = schemas[r["db"]]
            G = nx.Graph()
            G.add_nodes_from(T)  # declared FKs from the dumps' DDL (scripts/beaver_fks.py); gold join_keys are NOT used (would leak)
            G.add_edges_from((a, b) for a, b in FKS.get(r["db"], []) if a in T and b in T)
            gold = {t.lower().split(".")[-1] for t in json.loads(r["tables"])}
            items.append(dict(db=r["db"], question=r["question"], evidence=None, gold=gold & set(T) or gold,
                              tables=T, graph=G, split=split))
    return items, 0


def suite_items():
    from drl.suite import load_questions, load_schemas
    sch = load_schemas("postgres")
    return [dict(db=q.schema, question=q.question, evidence=None, gold=gold_tables(q.gold_sql) & set(sch[q.schema].tables),
                 tables=sch[q.schema].tables, graph=sch[q.schema].graph) for q in load_questions("postgres")], 0


if __name__ == "__main__":
    name = sys.argv[1] if len(sys.argv) > 1 else "bird"
    items, bad = {"bird": bird_items, "beaver": beaver_items, "suite": suite_items}[name]()
    k = int(os.environ.get("RR_K", "5"))
    out, rows = evaluate(items, name, max_tables=k)
    out["gold_parse_failures"] = bad
    (ROOT / "results").mkdir(exist_ok=True)
    (ROOT / "results" / (f"router_recall_{name}.json" if k == 5 else f"router_recall_{name}_k{k}.json")).write_text(json.dumps(out, indent=2))
    print(json.dumps(out, indent=1))
