#!/usr/bin/env python3
"""JAR-style baseline on BIRD-XL (faithful-in-spirit REIMPLEMENTATION, not the authors' code).
JAR (Chen et al., join-aware retrieval) selects a k-table set maximising relevance + coverage of the question's
elements + join compatibility, solved there as a mixed-integer program over a fine-tuned re-ranker's scores.
Here: candidates = bge-m3 dense top-30; relevance = cosine; coverage = new question content tokens matched by the
table's name/columns; join compatibility = 1 if FK-adjacent to an already-selected table; greedy (not MIP), no
fine-tuned re-ranker. Weights fixed a priori (1, 1, 0.5); no tuning on the evaluation questions.
  python scripts/bird_xl_jar.py   -> results/bird_xl/requests_jr_xl.jsonl + manifest_jr.json (same prompt as bird_xl.py)"""
import gzip, json, re, sys
from collections import Counter
from pathlib import Path
import numpy as np
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT / "src")); sys.path.insert(0, str(ROOT / "scripts"))
import bird_xl as BX  # noqa
from merged_catalog import merged_catalog  # noqa
from drl.context import serialize_context  # noqa
from drl.prompts import build_prompt  # noqa
from drl.routers import gold_tables, ntok, set_metrics  # noqa
STOP = set("the a an of in on for to and or with by from what which how many is are was were be list show give find all each per who whose that this as at than more less most least number name names".split())
tok = lambda s: {w for w in re.findall(r"[a-z0-9]+", s.lower().replace("_", " ")) if len(w) > 2 and w not in STOP}

def jar_select(names, sims, ttoks, G, qtoks, k=10, n_cand=30, wc=1.0, wj=0.5):
    order = list(np.lexsort((np.array(names), -sims)))[:n_cand]
    cand = [names[j] for j in order]; rel = {names[j]: float(sims[j]) for j in order}
    sel, covered = [], set()
    while len(sel) < k and len(sel) < len(cand):
        def gain(t):
            cov = len((ttoks[t] & qtoks) - covered) / max(1, len(qtoks))
            join = 1.0 if any(G.has_edge(t, s) or G.has_edge(s, t) for s in sel) else 0.0
            return rel[t] + wc * cov + (wj * join if sel else 0.0)
        best = max((t for t in cand if t not in sel), key=lambda t: (gain(t), t))
        sel.append(best); covered |= ttoks[best] & qtoks
    return sel

def main():
    T, G, _ = merged_catalog(); names = list(T); E = {}
    with gzip.open(ROOT / "results/dense/embeddings_bge_m3.jsonl.gz", "rt") as f:
        for l in f:
            d = json.loads(l)
            if d["id"].startswith(("T|merged|", "Q|bird|")):
                v = np.asarray(d["emb"], dtype=np.float32); E[d["id"]] = v / (np.linalg.norm(v) + 1e-12)
    M = np.stack([E[f"T|merged|{t}"] for t in names])
    ttoks = {t: tok(serialize_context({t: T[t]})) for t in names}
    man, reqs = {}, []
    # same 500-question sample as bird_xl.py (read from its manifest instead of re-running every gold query)
    from merged_catalog import bird_questions
    ids = sorted({v['i'] for v in json.loads((BX.OUT / 'manifest_q7.json').read_text())['items'].values()})
    allq = {q['i']: q for q in bird_questions()}
    for q in [allq[i] for i in ids]:
        text = (q["question"] + " " + (q.get("evidence") or "")).strip()
        sel = jar_select(names, M @ E[f"Q|bird|{q['i']}"], ttoks, G, tok(text))
        try: gold = {f"{q['db']}.{t}" for t in gold_tables(q["sql"], "sqlite")} & set(T)
        except Exception: gold = set()
        ctx = serialize_context({t: T[t] for t in sel}); p = build_prompt(q["question"], ctx, "sqlite", q.get("evidence"))
        m = set_metrics(set(sel), gold, G); cid = f"jrx_{q['i']}__JAR"
        man[cid] = {"i": q["i"], "db": q["db"], "cond": "JAR", "covering": bool(m["covering"]), "recall": float(m["recall"]),
                    "n_tables": len(sel), "ctx_o200k": ntok(ctx), "prompt_o200k": ntok(p["system"] + "\n" + p["user"])}
        reqs.append({"custom_id": cid, "params": {"system": p["system"], "messages": [{"role": "user", "content": p["user"]}], "max_tokens": 1024}})
    (BX.OUT / "requests_jr_xl.jsonl").write_text("".join(json.dumps(r) + "\n" for r in reqs))
    (BX.OUT / "manifest_jr.json").write_text(json.dumps({"items": man}))
    n = len(man); print(n, "covering", sum(v["covering"] for v in man.values()) / n, "recall", sum(v["recall"] for v in man.values()) / n,
          "ctx", sum(v["ctx_o200k"] for v in man.values()) / n)

if __name__ == "__main__":
    main()
