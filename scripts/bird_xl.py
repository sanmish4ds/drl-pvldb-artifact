#!/usr/bin/env python3
"""External large-catalog test (BIRD-XL): BIRD dev questions against ONE merged catalog of 951 tables
(11 BIRD-dev databases + 166 Spider databases as distractors, db-qualified; scripts/merged_catalog.py).
Conditions (same prompt template, SQLite dialect, question + evidence): B0 = whole merged catalog;
B2NH = hint-free DRL router k=10 over the merged FK graph (routing text = question + evidence);
DENSE = bge-m3 cosine top-10; DRLD = DRL FK closure seeded by the dense ranking; HYB = BM25 + dense reciprocal-rank fusion top-10. First attempts only.
Sample: 500 BIRD-dev questions (random.Random(2027)); the 2 questions whose gold SQL fails are excluded.
Prediction runs on an in-memory SQLite with the question's database ATTACHed (read-only) under its db name, so
db-qualified names resolve, unqualified names resolve too (single attached db), and other databases do not exist.
  build --tag q14   -> results/bird_xl/requests_<tag>_xl.jsonl + manifest.json
  score --tag q14 --results r.jsonl --out results/bird_xl/<tag>"""
import argparse, gzip, json, random, sqlite3, sys, time
from collections import Counter
from pathlib import Path
import numpy as np
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT / "src")); sys.path.insert(0, str(ROOT / "scripts"))
from merged_catalog import merged_catalog, bird_questions  # noqa
from dense_baselines import drl_dense  # noqa
from drl.context import serialize_context  # noqa
from drl.prompts import build_prompt  # noqa
from drl.routers import BM25Tables, drl_route, gold_tables, ntok, set_metrics  # noqa
DBDIR = ROOT / "data/bird/dev_20240627/dev_databases"; K = 10; OUT = ROOT / "results/bird_xl"
BAD = {}

def gold_run(db, sql):
    con = sqlite3.connect(f"file:{DBDIR / db / (db + '.sqlite')}?mode=ro", uri=True)
    try: return con.execute(sql).fetchall(), None
    except Exception as e: return None, str(e)
    finally: con.close()

def pred_run(db, sql, limit_s=30):
    con = sqlite3.connect(":memory:")
    con.execute(f"ATTACH DATABASE 'file:{DBDIR / db / (db + '.sqlite')}?mode=ro' AS \"{db}\"")
    t0 = time.monotonic(); con.set_progress_handler(lambda: 1 if time.monotonic() - t0 > limit_s else 0, 10000)
    try: return con.execute(sql).fetchall(), None
    except Exception as e: return None, f"{type(e).__name__}: {e}"
    finally: con.close()

def sample():
    qs = bird_questions(); rng = random.Random(2027); idx = list(range(len(qs))); rng.shuffle(idx)
    out = []
    for i in idx:
        q = qs[i]
        if gold_run(q["db"], q["sql"])[1] is not None: continue
        out.append(q)
        if len(out) == 500: break
    return sorted(out, key=lambda q: q["i"])

def build(tag):
    T, G, origin = merged_catalog(); names = list(T); bm = BM25Tables(T)
    E = {}
    with gzip.open(ROOT / "results/dense/embeddings_bge_m3.jsonl.gz", "rt") as f:
        for l in f:
            d = json.loads(l)
            if d["id"].startswith(("T|merged|", "Q|bird|")):
                v = np.asarray(d["emb"], dtype=np.float32); E[d["id"]] = v / (np.linalg.norm(v) + 1e-12)
    M = np.stack([E[f"T|merged|{t}"] for t in names])
    full = serialize_context(T); man = {}; reqs = []
    for q in sample():
        text = (q["question"] + " " + (q.get("evidence") or "")).strip()
        s = M @ E[f"Q|bird|{q['i']}"]; dense = [names[j] for j in np.lexsort((np.array(names), -s))]
        rb = {t: j for j, t in enumerate(bm.rank(text))}; rd = {t: j for j, t in enumerate(dense)}
        hyb = sorted(names, key=lambda t: (-(1 / (60 + rd[t]) + 1 / (60 + rb[t])), t))
        try: gold = {f"{q['db']}.{t}" for t in gold_tables(q["sql"], "sqlite")} & set(T)
        except Exception: gold = set()
        sels = {"B0": names, "B2NH": drl_route(T, G, text, None, K), "DENSE": dense[:K], "HYB": hyb[:K], "DRLD": drl_dense(G, dense, K)}
        for cond, sel in sels.items():
            ctx = full if cond == "B0" else serialize_context({t: T[t] for t in sel})
            p = build_prompt(q["question"], ctx, "sqlite", q.get("evidence"))
            cid = f"{tag}x_{q['i']}__{cond}"
            m = set_metrics(set(sel), gold, G) if cond != "B0" else {"covering": True, "recall": 1.0}
            man[cid] = {"i": q["i"], "db": q["db"], "cond": cond, "covering": bool(m["covering"]), "recall": float(m["recall"]),
                        "n_tables": len(sel), "ctx_o200k": ntok(ctx), "prompt_o200k": ntok(p["system"] + "\n" + p["user"])}
            reqs.append({"custom_id": cid, "params": {"system": p["system"], "messages": [{"role": "user", "content": p["user"]}], "max_tokens": 1024}})
    # routers first, the long full-catalog prompts last
    reqs.sort(key=lambda r: (man[r["custom_id"]]["cond"] == "B0", r["custom_id"]))
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / f"requests_{tag}_xl.jsonl").write_text("".join(json.dumps(r) + "\n" for r in reqs))
    (OUT / f"manifest_{tag}.json").write_text(json.dumps({"n_tables": len(T), "n_bird_tables": sum(v == "bird" for v in origin.values()),
                                                   "full_ctx_o200k": ntok(full), "items": man}))
    c = Counter(v["cond"] for v in man.values())
    print(len(reqs), dict(c), "max prompt", max(v["prompt_o200k"] for v in man.values()),
          {k: sum(v["covering"] for v in man.values() if v["cond"] == k) / c[k] for k in c})

def score(tag, files, outdir):
    from drl.admission import extract_sql
    from drl.backends import AnthropicBatchBackend
    be = AnthropicBatchBackend(); man = json.loads((OUT / f"manifest_{tag}.json").read_text())["items"]
    qs = {q["i"]: q for q in bird_questions()}; recs = []; gc = {}
    for fn in files:
        for l in open(fn):
            if not l.strip(): continue
            d = json.loads(l)
            if d["custom_id"] not in man: continue
            m = man[d["custom_id"]]; q = qs[m["i"]]; g = be.parse_result(d)
            if q["i"] not in gc: gc[q["i"]] = gold_run(q["db"], q["sql"])[0]
            sql = extract_sql(g.raw_text, "sqlite", check_functions=False) if g.raw_text else None
            r = dict(m, custom_id=d["custom_id"], pred_sql=sql, input_tokens=g.input_tokens, output_tokens=g.output_tokens)
            if sql is None: r["outcome"] = "unparseable"
            else:
                rows, err = pred_run(q["db"], sql); r["error"] = err
                r["outcome"] = "exec_error" if rows is None else ("delivered_correct" if set(rows) == set(gc[q["i"]]) else "delivered_incorrect")
            recs.append(r)
    o = ROOT / outdir; o.mkdir(parents=True, exist_ok=True)
    (o / "records.jsonl").write_text("".join(json.dumps(r, default=str) + "\n" for r in recs))
    summ = {}
    for r in recs:
        s = summ.setdefault(r["cond"], Counter()); s["n"] += 1; s[r["outcome"]] += 1; s["covering"] += r["covering"]
    print(json.dumps({k: dict(v, ex=v["delivered_correct"] / v["n"]) for k, v in summ.items()}, indent=1))

if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("cmd"); ap.add_argument("--tag", default="q14")
    ap.add_argument("--results", nargs="*", default=[]); ap.add_argument("--out", default=None); a = ap.parse_args()
    build(a.tag) if a.cmd == "build" else score(a.tag, a.results, a.out)
