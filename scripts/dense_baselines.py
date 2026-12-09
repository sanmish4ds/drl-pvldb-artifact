#!/usr/bin/env python3
"""DRLD = DRL FK closure seeded by the dense ranking (scripts: drl_dense).
Dense (bge-m3 via local Ollama) and hybrid (BM25 + dense, reciprocal-rank fusion, k0=60) table retrieval
baselines at k=10, with the SAME prompt template and harness as B2NH@10 (plain top-k, no FK closure).
  build  --tag q14            -> results/dense/requests_<tag>_dense.jsonl  (ids <tag>d_<qid>__B2 / <tag>h_<qid>__B2)
  score  --tag q14 --results r.jsonl [repairs.jsonl] --out results/dense/<tag>_suite
         pass per retriever: setups B2 (first attempt) and B3 (admission -> typing -> NULL policy -> advisory
         plan gate -> execution, one repair turn; repairs <tag>{d,h}_<qid>__B3__r1 -> pending_repairs.jsonl)
  recall                      -> results/dense/recall_suite.json (all-gold recall@10 of DRL-NH, dense, hybrid, BM25)"""
import argparse, gzip, json, shutil, sys, tempfile
from pathlib import Path
import numpy as np
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT / "src"))
import drl.routers as R  # noqa
import drl.runner as RUN  # noqa
from drl.backends import ReplayBackend  # noqa
from drl.context import serialize_context  # noqa
from drl.suite import connector, load_questions, load_schemas  # noqa
K = 10; EMB = ROOT / "results/dense/embeddings_bge_m3.jsonl.gz"
_orig = R.build_contexts

def load_emb():
    E = {}
    with gzip.open(EMB, "rt") as f:
        for l in f:
            d = json.loads(l); v = np.asarray(d["emb"], dtype=np.float32); E[d["id"]] = v / (np.linalg.norm(v) + 1e-12)
    return E

def drl_dense(graph, dense, k=K, n_seeds=3):
    """DRL with dense seeds: top-n_seeds dense tables, then their FK neighbours by dense rank, then dense fill."""
    sel = list(dense[:n_seeds]); pos = {t: i for i, t in enumerate(dense)}; cand = {}
    for s in sel:
        if graph.has_node(s):
            for n in graph.neighbors(s):
                if n not in sel: cand[n] = pos.get(n, 10**9)
    for n in sorted(cand, key=lambda t: (cand[t], t)):
        if len(sel) >= k: break
        sel.append(n)
    for t in dense:
        if len(sel) >= k: break
        if t not in sel: sel.append(t)
    return sel


def rankers(E, sch, qs):
    """qid -> {'dense': [...], 'hybrid': [...], 'bm25': [...]} full rankings within the question's schema."""
    out = {}
    for q in qs:
        si = sch[q.schema]; names = list(si.tables)
        M = np.stack([E[f"T|suite|{q.schema}|{t}"] for t in names]); s = M @ E[f"Q|suite|{q.id}"]
        dense = [names[i] for i in np.lexsort((np.array(names), -s))]
        bm = si.bm25.rank(q.question) if si.bm25 else R.BM25Tables(si.tables).rank(q.question)
        rd = {t: i for i, t in enumerate(dense)}; rb = {t: i for i, t in enumerate(bm)}
        hyb = sorted(names, key=lambda t: (-(1 / (60 + rd[t]) + 1 / (60 + rb[t])), t))
        out[q.id] = {"dense": dense, "hybrid": hyb, "bm25": bm, "drld": drl_dense(si.graph, dense)}
    return out

def patch(sel_by_key):
    def f(question, gold_sql, tables, graph, *a, **kw):
        c = _orig(question, gold_sql, tables, graph, *a, **{**kw, "k": K})
        s = sel_by_key[(question, id(tables))]
        c["B2"] = c["B3"] = serialize_context({t: tables[t] for t in s})
        return c
    RUN.build_contexts = f

def keyed(qs, sch, rk, which):
    return {(q.question, id(sch[q.schema].tables)): rk[q.id][which][:K] for q in qs}

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("cmd"); ap.add_argument("--tag", default="q14")
    ap.add_argument("--results", nargs="*", default=[]); ap.add_argument("--out", default=None); a = ap.parse_args()
    qs = load_questions("postgres"); E = load_emb()
    if a.cmd == "recall":
        sch = load_schemas("postgres"); rk = rankers(E, sch, qs); res = {}
        for name in ("dense", "hybrid", "bm25", "drl_nh", "drld"):
            cov = []
            for q in qs:
                si = sch[q.schema]; gold = R.gold_tables(q.gold_sql) & set(si.tables)
                sel = R.drl_route(si.tables, si.graph, q.question, None, K) if name == "drl_nh" else rk[q.id][name][:K]
                m = R.set_metrics(set(sel), gold, si.graph); cov.append((m["covering"], m["join_safe"], R.ntok(serialize_context({t: si.tables[t] for t in sel}))))
            res[name] = {"all_gold_recall@10": sum(c for c, _, _ in cov) / len(cov), "join_safe": sum(j for _, j, _ in cov) / len(cov),
                         "ctx_tokens_mean": sum(t for _, _, t in cov) / len(cov)}
        (ROOT / "results/dense/recall_suite.json").write_text(json.dumps(res, indent=1)); print(json.dumps(res, indent=1)); return
    if a.cmd == "build":
        sch = load_schemas("postgres"); rk = rankers(E, sch, qs); lines = []
        for c, which in (("d", "dense"), ("h", "hybrid"), ("f", "drld")):
            patch(keyed(qs, sch, rk, which))
            reqs, _ = RUN.build_round1(qs, sch, RUN.RunConfig(setups=("B2",)))
            for r in reqs:
                lines.append(json.dumps({"custom_id": f"{a.tag}{c}_{r.custom_id}", "params": {"system": r.system, "messages": r.messages, "max_tokens": r.max_tokens}}))
        p = ROOT / f"results/dense/requests_{a.tag}_dense.jsonl"; p.write_text("\n".join(lines) + "\n"); print(len(lines), "->", p); return
    if a.cmd == "score":
        conn = connector("postgres"); sch = load_schemas("postgres", conn); rk = rankers(E, sch, qs)
        store = {}
        for fn in a.results:
            for l in open(fn):
                if l.strip(): d = json.loads(l); store[d["custom_id"]] = d
        out = ROOT / a.out
        if out.exists(): shutil.rmtree(out)
        out.mkdir(parents=True); tmp = Path(tempfile.mkdtemp()); recs = []; pend = []
        for c, which, label in (("d", "dense", "DENSE"), ("h", "hybrid", "HYB"), ("f", "drld", "DRLD")):
            P = f"{a.tag}{c}_"; patch(keyed(qs, sch, rk, which))
            f = tmp / f"{c}.jsonl"; f.write_text("".join(json.dumps(d) + "\n" for k, d in store.items() if k.startswith(P)))
            be = ReplayBackend([f], pending_path=tmp / f"pend_{c}.jsonl", id_prefix=P, model=a.tag)
            RUN.run_paired(qs, sch, be, conn, RUN.RunConfig(dialect="postgres", setups=("B2", "B3")), out / c)
            for l in open(out / c / "records.jsonl"):
                r = json.loads(l); r["setup"] = {"B2": f"{label}@10", "B3": f"{label}+B3@10"}[r["setup"]]
                if r.get("backend_error") == "pending" or r.get("outcome") is None: continue
                recs.append(r)
            if (tmp / f"pend_{c}.jsonl").exists():
                for l in open(tmp / f"pend_{c}.jsonl"):
                    d = json.loads(l); p = d["params"]
                    pend.append({"custom_id": P + d["custom_id"], "params": {"system": p["system"], "messages": p["messages"], "max_tokens": p["max_tokens"]}})
        with open(out / "records.jsonl", "w") as f:
            for r in recs: f.write(json.dumps(r) + "\n")
        if pend:
            with open(out / "pending_repairs.jsonl", "w") as f:
                for d in pend: f.write(json.dumps(d) + "\n")
        summ = {}
        for r in recs:
            s = summ.setdefault(r["setup"], {"n": 0, "correct": 0}); s["n"] += 1; s["correct"] += r["outcome"] == "delivered_correct"
        print(json.dumps({"pending_repairs": len(pend), "summary": summ}, indent=1))

if __name__ == "__main__":
    main()
