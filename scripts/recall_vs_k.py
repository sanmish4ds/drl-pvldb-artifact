#!/usr/bin/env python3
"""$0 offline: all-gold recall and context tokens vs router cap k (hint-free and hint-boosted router;
lexical top-k at the router's token budget), on the suite and BIRD dev. Writes results/recall_vs_k.json."""
import json, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT / "src")); sys.path.insert(0, str(ROOT / "scripts"))
from drl.context import serialize_context  # noqa: E402
from drl.routers import BM25Tables, drl_route, lex_topk_budget, ntok  # noqa: E402
import router_recall as rr  # noqa: E402
from drl.suite import load_questions, load_schemas  # noqa: E402
out = {}
sch = load_schemas("postgres")
suite = [dict(db=q.schema, question=q.question, gold=rr.gold_tables(q.gold_sql) & set(sch[q.schema].tables),
              tables=sch[q.schema].tables, graph=sch[q.schema].graph, hints=sch[q.schema].hints_for_boost) for q in load_questions("postgres")]
bird, _ = rr.bird_items()
for name, items in (("suite", suite), ("bird", bird)):
    res = {}
    bm = {}
    for k in (3, 5, 8, 10, 15):
        acc = {"DRL": [0, 0], "LEX@budget": [0, 0], "full_tokens": 0}
        if name == "suite":
            acc["DRL_hint"] = [0, 0]
        for it in items:
            T, G = it["tables"], it["graph"]
            b = bm.setdefault(it["db"], BM25Tables(T))
            sel = drl_route(T, G, it["question"], None, k)
            tok = ntok(serialize_context({t: T[t] for t in sel}))
            lex = lex_topk_budget(b, T, it["question"], tok)
            acc["DRL"][0] += it["gold"] <= set(sel); acc["DRL"][1] += tok
            acc["LEX@budget"][0] += it["gold"] <= set(lex); acc["LEX@budget"][1] += ntok(serialize_context({t: T[t] for t in lex}))
            if name == "suite":
                sh = drl_route(T, G, it["question"], it["hints"], k)
                acc["DRL_hint"][0] += it["gold"] <= set(sh); acc["DRL_hint"][1] += ntok(serialize_context({t: T[t] for t in sh}))
        n = len(items)
        res[k] = {r: {"all_gold_recall": v[0] / n, "mean_tokens": v[1] / n} for r, v in acc.items() if r != "full_tokens"}
    out[name] = {"n": len(items), "by_k": res}
(ROOT / "results/recall_vs_k.json").write_text(json.dumps(out, indent=1))
print(json.dumps(out, indent=1))
