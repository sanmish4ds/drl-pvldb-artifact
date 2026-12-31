#!/usr/bin/env python3
"""Figure 2: all-gold coverage and gold-table recall vs K for five retrievers.

Offline, no model calls. Suite uses the question only. BIRD-XL uses question
and evidence, matching the paper. Writes results/recall_fig2.json.

BIRD-XL needs data/bird/ (download separately) and the frozen bge-m3 embeddings.
"""
import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))
from dense_baselines import drl_dense, load_emb  # noqa: E402
from drl.routers import BM25Tables, drl_route, gold_tables  # noqa: E402
from drl.suite import load_questions, load_schemas  # noqa: E402

KS = (3, 5, 10, 20, 50)


def metrics(sel, gold):
    gold = set(gold)
    sel = set(sel)
    return {
        "all_gold": bool(gold) and gold <= sel,
        "recall": (len(gold & sel) / len(gold)) if gold else 1.0,
    }


def suite_curves():
    sch = load_schemas("postgres")
    E = load_emb()
    qs = load_questions("postgres")
    acc = {k: {n: {"all": 0, "rec": 0.0} for n in ("DRL", "BM25", "DENSE", "HYB", "DRLD")} for k in KS}
    for q in qs:
        si = sch[q.schema]
        names = list(si.tables)
        gold = gold_tables(q.gold_sql) & set(names)
        M = np.stack([E[f"T|suite|{q.schema}|{t}"] for t in names])
        s = M @ E[f"Q|suite|{q.id}"]
        dense = [names[i] for i in np.lexsort((np.array(names), -s))]
        bm = (si.bm25.rank(q.question) if si.bm25 else BM25Tables(si.tables).rank(q.question))
        rd = {t: i for i, t in enumerate(dense)}
        rb = {t: i for i, t in enumerate(bm)}
        hyb = sorted(names, key=lambda t: (-(1 / (60 + rd[t]) + 1 / (60 + rb[t])), t))
        for k in KS:
            sels = {
                "DRL": drl_route(si.tables, si.graph, q.question, None, k),
                "BM25": bm[:k],
                "DENSE": dense[:k],
                "HYB": hyb[:k],
                "DRLD": drl_dense(si.graph, dense, k=k),
            }
            for name, sel in sels.items():
                m = metrics(sel, gold)
                acc[k][name]["all"] += m["all_gold"]
                acc[k][name]["rec"] += m["recall"]
    n = len(qs)
    return {str(k): {name: {"all_gold": v["all"] / n, "mean_recall": v["rec"] / n} for name, v in acc[k].items()} for k in KS}


def xl_curves():
    import bird_xl_followup as F
    KS = (3, 5, 8, 10, 15, 20, 30, 50)  # all points in the published BIRD-XL panels
    T, G, _ = F.load_catalog()
    names = list(T)
    E, M = F.load_embeddings(names)
    bm = BM25Tables(T)
    acc = {k: {n: {"all": 0, "rec": 0.0} for n in ("DRL", "BM25", "DENSE", "HYB", "DRLD")} for k in KS}
    qs = F.sample_questions()
    for q in qs:
        text = F.question_text(q)
        dense = F.dense_rank(names, M, E, q["i"])
        keyword = bm.rank(text)
        rd = {t: i for i, t in enumerate(dense)}
        rb = {t: i for i, t in enumerate(keyword)}
        hyb = sorted(names, key=lambda t: (-(1 / (60 + rd[t]) + 1 / (60 + rb[t])), t))
        gold = F.gold_tables_qualified(q, T)
        for k in KS:
            sels = {
                "DRL": drl_route(T, G, text, None, k),
                "BM25": keyword[:k],
                "DENSE": dense[:k],
                "HYB": hyb[:k],
                "DRLD": drl_dense(G, dense, k=k),
            }
            for name, sel in sels.items():
                m = metrics(sel, gold)
                acc[k][name]["all"] += m["all_gold"]
                acc[k][name]["rec"] += m["recall"]
    n = len(qs)
    return {str(k): {name: {"all_gold": v["all"] / n, "mean_recall": v["rec"] / n} for name, v in acc[k].items()} for k in KS}


if __name__ == "__main__":
    out = {"suite": suite_curves()}
    try:
        out["bird_xl"] = xl_curves()
    except SystemExit as e:
        out["bird_xl"] = {"status": "NOT COMPUTED", "reason": str(e)}
    dest = ROOT / "results/recall_fig2.json"
    dest.write_text(json.dumps(out, indent=1))
    print(json.dumps(out, indent=1))
    print("wrote", dest)
