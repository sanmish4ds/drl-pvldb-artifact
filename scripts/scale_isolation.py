#!/usr/bin/env python3
"""Scale-isolation generator (offline, $0).
Fix question, gold SQL and the relevant subgraph (gold tables + their declared FK edges);
add N irrelevant tables (a fraction with names/columns colliding with gold tables),
and vary the fraction of gold-subgraph FK edges that stay visible. Measure DRL-router
and LEX@same-budget recall vs N.
  PYTHONHASHSEED=0 python scripts/scale_isolation.py --sample 200 --seeds 2   (as reported)
Writes results/scale_isolation.json"""
import argparse
import json
import random
import sys
from collections import defaultdict
from pathlib import Path

import networkx as nx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from drl.context import serialize_context  # noqa: E402
from drl.routers import BM25Tables, drl_route, gold_tables, lex_topk_budget, ntok, set_metrics  # noqa: E402
from drl.suite import load_questions, load_schemas  # noqa: E402

WORDS = ("ledger batch audit event queue job task config setting vendor asset metric log archive staging "
         "snapshot policy rule tag label region zone device sensor reading shipment carrier route invoice "
         "budget forecast campaign lead ticket incident change release build artifact license contract "
         "feature flag experiment cohort session token webhook partner channel catalog bundle tier quota").split()
SUFFIX = ("hist", "archive", "stage", "bak", "v2", "tmp", "snapshot", "audit", "log", "mirror")


def relevant_subgraph(q, si):
    gold = gold_tables(q.gold_sql) & set(si.tables)
    # keep gold tables plus shortest FK bridges between them in the ORIGINAL schema
    keep = set(gold)
    gl = sorted(gold)
    for i in range(len(gl)):
        for j in range(i + 1, len(gl)):
            try:
                keep |= set(nx.shortest_path(si.graph, gl[i], gl[j]))
            except (nx.NetworkXNoPath, nx.NodeNotFound):
                pass
    T = {t: list(si.tables[t]) for t in sorted(keep)}
    E = [(a, b) for a, b in si.graph.subgraph(keep).edges()]
    return gold, T, E


def make_instance(gold, T, E, n_add, p_collide, fk_visible, rng):
    tables = {t: list(c) for t, c in T.items()}
    g = nx.Graph()
    g.add_nodes_from(tables)
    kept = [e for e in E if rng.random() < fk_visible]
    g.add_edges_from(kept)
    base = list(T)
    added = []
    for i in range(n_add):
        if rng.random() < p_collide:
            src = rng.choice(base)
            name = f"{src}_{rng.choice(SUFFIX)}_{i}"
            cols = list(T[src]) + [f"{rng.choice(WORDS)}_{k}" for k in range(rng.randint(0, 3))]
        else:
            name = f"{rng.choice(WORDS)}_{rng.choice(WORDS)}_{i}"
            cols = [f"{name}_id"] + [f"{rng.choice(WORDS)}_{rng.choice(WORDS)}" for _ in range(rng.randint(3, 10))]
        tables[name] = cols
        g.add_node(name)
        added.append(name)
        # connect: to an earlier distractor and sometimes to a relevant table (raises its degree)
        if len(added) > 1 and rng.random() < 0.8:
            g.add_edge(name, rng.choice(added[:-1]))
        if rng.random() < 0.15:
            g.add_edge(name, rng.choice(base))
    return tables, g


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sample", type=int, default=300)
    ap.add_argument("--seeds", type=int, default=3)
    a = ap.parse_args()
    sch = load_schemas("postgres")
    qs = [q for q in load_questions("postgres") if len(gold_tables(q.gold_sql)) >= 1]
    rng0 = random.Random(20261201)
    qs = rng0.sample(qs, min(a.sample, len(qs)))
    grid_n = (0, 10, 50, 100, 250, 500, 1000)
    grid_collide = (0.0, 0.2)
    grid_fk = (1.0, 0.5, 0.0)
    agg = defaultdict(lambda: defaultdict(list))
    for qi, q in enumerate(qs):
        gold, T, E = relevant_subgraph(q, sch[q.schema])
        for n in grid_n:
            for pc in grid_collide:
                for fk in grid_fk:
                    for s in range(a.seeds):
                        rng = random.Random(hash((q.id, n, pc, fk, s)) & 0xFFFFFFFF)
                        tables, g = make_instance(gold, T, E, n, pc, fk, rng)
                        drl = drl_route(tables, g, q.question, None, 5)
                        budget = ntok(serialize_context({t: tables[t] for t in drl}))
                        lex = lex_topk_budget(BM25Tables(tables), tables, q.question, budget)
                        for name, sel in (("DRL", drl), ("LEX@budget", lex)):
                            m = set_metrics(set(sel), gold, g)
                            k = f"n={n}|collide={pc}|fk_visible={fk}|{name}"
                            for f in ("recall", "covering", "join_safe"):
                                agg[k][f].append(float(m[f]))
                            agg[k]["full_tokens"].append(ntok(serialize_context(tables)) if s == 0 and name == "DRL" else None)
    out = {"n_questions": len(qs), "seeds": a.seeds, "grid": {"n_added": grid_n, "p_collide": grid_collide,
           "fk_visible": grid_fk}, "results": {}}
    for k, d in agg.items():
        ft = [x for x in d["full_tokens"] if x is not None]
        out["results"][k] = {"mean_recall": sum(d["recall"]) / len(d["recall"]),
                             "all_gold_recall": sum(d["covering"]) / len(d["covering"]),
                             "join_safe": sum(d["join_safe"]) / len(d["join_safe"]),
                             "mean_full_schema_tokens": (sum(ft) / len(ft)) if ft else None, "n": len(d["recall"])}
    (ROOT / "results").mkdir(exist_ok=True)
    (ROOT / "results" / "scale_isolation.json").write_text(json.dumps(out, indent=1))
    for k in sorted(out["results"], key=lambda x: (x.split("|")[1], x.split("|")[2], x.split("|")[3], int(x.split("|")[0][2:]))):
        r = out["results"][k]
        print(f"{k:55s} allgold={r['all_gold_recall']:.3f} mean={r['mean_recall']:.3f} joinsafe={r['join_safe']:.3f}")


if __name__ == "__main__":
    main()
