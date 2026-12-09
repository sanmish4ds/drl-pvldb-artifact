#!/usr/bin/env python3
"""BEAVER paired evaluation (local Qwen via Ollama, replayed): B0 full catalog vs DRL router (hint-free) vs dense (bge-m3)
vs hybrid (BM25+dense RRF) vs DRL-over-dense, all at k=10, each plain and with admission + typing + one repair turn (B3).
Gold and predictions execute on a dedicated box MariaDB 11.8 instance (/workspace/beaver-mariadb, lower_case_table_names=1, as on the macOS MySQL the dumps came from) holding copies of the BEAVER MySQL dumps (dw, neutron; read-only user,
READ ONLY txn, 30 s timeout). EX = bag equality (as on the suite). Catalog = t_*.parquet; FK graph = declared FKs in the
dumps' DDL (data/beaver/fks.json); gold join_keys are never used.
  sample     -> results/beaver/sample.json   (dw_real: all 121 real questions; + 90 neutron + 89 dw synthetic, seed 2028;
                                             only questions whose gold SQL executes; nova (2 GB dump) not loaded)
  embedin    -> results/beaver/embed_inputs.jsonl (tables + every question; q+evidence for the sample)
  recall     -> results/beaver/recall_all.json (needs results/beaver/embeddings.jsonl)
  build --tag T -> results/beaver/requests_T.jsonl ; score --tag T --results f... -> results/beaver/scored_T/"""
import argparse, json, random, sys, time
from collections import Counter, defaultdict
from pathlib import Path
import numpy as np, networkx as nx, pandas as pd, pymysql
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT / "src"))
from drl.context import serialize_context  # noqa
from drl.prompts import build_prompt, repair_turn  # noqa
from drl.routers import BM25Tables, drl_route, ntok, set_metrics  # noqa
from drl.admission import extract_sql, execute_readonly  # noqa
from drl.pipeline import process_candidate  # noqa
from drl.diagnostics import rows_equal  # noqa
D = ROOT / "data/beaver"; OUT = ROOT / "results/beaver"; K = 10
DBS = ("dw", "neutron")

def catalogs():
    fks = json.loads((D / "fks.json").read_text()); C = {}
    for s in ("dw", "nova", "neutron"):
        t = pd.read_parquet(D / f"t_{s}.parquet"); T = {r.table_name: json.loads(r.column_names) for r in t.itertuples()}
        low = {k.lower(): k for k in T}; G = nx.Graph(); G.add_nodes_from(T)
        G.add_edges_from((low[a], low[b]) for a, b in fks.get(s, []) if a in low and b in low)
        C[s] = (T, G, low)
    return C

def questions():
    out = []
    for s in ("dw", "nova", "neutron", "dw_real"):
        for r in pd.read_parquet(D / f"q_{s}.parquet").itertuples():
            dk = [x for x in json.loads(r.domain_knowledge or "[]") if x]
            out.append({"id": r.id, "split": s, "db": r.db, "question": r.question, "sql": r.sql,
                        "gold_tables": [g.split(".")[-1] for g in json.loads(r.tables)], "evidence": " ".join(dk) or None})
    return out

def conn(db):
    return pymysql.connect(unix_socket="/workspace/beaver-mariadb/mysqld.sock", user="drl_beaver", database=db, autocommit=False)

def gold_rows(q):
    c = conn(q["db"])
    try: return execute_readonly(c, q["sql"], "mysql", 30000, check_functions=False), None
    except Exception as e: return None, f"{type(e).__name__}: {e}"
    finally: c.close()

def sample():
    rng = random.Random(2028); Q = questions(); by = defaultdict(list)
    for q in Q: by[q["split"]].append(q)
    pick = []
    for split, n in (("dw_real", None), ("neutron", 90), ("dw", 89)):
        pool = by[split][:]; rng.shuffle(pool); got = 0
        for q in pool:
            if n is not None and got >= n: break
            rows, err = gold_rows(q)
            if err: print("gold error", q["id"], err[:100]); continue
            pick.append(q["id"]); got += 1
        print(split, got)
    (OUT / "sample.json").write_text(json.dumps(pick))

def embedin():
    C = catalogs(); out = []
    for s, (T, G, low) in C.items():
        for t, cols in T.items():
            out.append({"id": f"T|{s}|{t}", "text": f"table {t.lower().replace('_', ' ')} with columns: {', '.join(c.lower().replace('_', ' ') for c in cols)}"})
    S = set(json.loads((OUT / "sample.json").read_text())) if (OUT / "sample.json").exists() else set()
    for q in questions():
        out.append({"id": f"Q|{q['id']}", "text": q["question"]})
        if q["id"] in S and q["evidence"]: out.append({"id": f"QE|{q['id']}", "text": q["question"] + " " + q["evidence"]})
    (OUT / "embed_inputs.jsonl").write_text("".join(json.dumps(r) + "\n" for r in out)); print(len(out))

def load_emb():
    E = {}
    for l in open(OUT / "embeddings.jsonl"):
        d = json.loads(l); v = np.asarray(d["emb"], dtype=np.float32); E[d["id"]] = v / (np.linalg.norm(v) + 1e-12)
    return E

def drl_dense(G, dense, k=K, n_seeds=3):
    sel = list(dense[:n_seeds]); pos = {t: i for i, t in enumerate(dense)}; cand = {}
    for s in sel:
        for n in G.neighbors(s):
            if n not in sel: cand[n] = pos.get(n, 10**9)
    for n in sorted(cand, key=lambda t: (cand[t], t)):
        if len(sel) >= k: break
        sel.append(n)
    for t in dense:
        if len(sel) >= k: break
        if t not in sel: sel.append(t)
    return sel

def selections(q, C, E, bm, text_key):
    T, G, low = C[q["db"]]; names = sorted(T)
    text = q["question"] if text_key == "Q" else (q["question"] + " " + (q["evidence"] or "")).strip()
    ek = f"{text_key}|{q['id']}" if f"{text_key}|{q['id']}" in E else f"Q|{q['id']}"
    M = np.stack([E[f"T|{q['db']}|{t}"] for t in names]); s = M @ E[ek]
    dense = [names[j] for j in np.lexsort((np.array(names), -s))]
    rb = {t: j for j, t in enumerate(bm[q["db"]].rank(text))}; rd = {t: j for j, t in enumerate(dense)}
    hyb = sorted(names, key=lambda t: (-(1 / (60 + rd[t]) + 1 / (60 + rb.get(t, len(names)))), t))
    return {"B0": names, "B2NH": drl_route(T, G, text, None, K), "DENSE": dense[:K], "HYB": hyb[:K], "DRLD": drl_dense(G, dense, K)}

def gold_set(q, C):
    T, G, low = C[q["db"]]; return {low[g.lower()] for g in q["gold_tables"] if g.lower() in low}

def recall():
    C = catalogs(); E = load_emb(); bm = {s: BM25Tables(C[s][0]) for s in C}; agg = defaultdict(list)
    for q in questions():
        if q["split"] == "dw_real": continue   # dw_real duplicates the dw catalog; reported within the EX sample
        g = gold_set(q, C); G = C[q["db"]][1]
        for cond, sel in selections(q, C, E, bm, "Q").items():
            if cond == "B0": continue
            m = set_metrics(set(sel), g, G)
            agg[cond].append((m["covering"], m["recall"], m["join_safe"], ntok(serialize_context({t: C[q["db"]][0][t] for t in sel})), q["split"]))
    res = {}
    for c, v in agg.items():
        res[c] = {"n": len(v), "all_gold": sum(x[0] for x in v) / len(v), "mean_recall": sum(x[1] for x in v) / len(v),
                  "join_safe": sum(x[2] for x in v) / len(v), "tokens": sum(x[3] for x in v) / len(v),
                  "by_split": {s: sum(x[0] for x in v if x[4] == s) / max(1, sum(x[4] == s for x in v)) for s in ("dw", "nova", "neutron")}}
    (OUT / "recall_all.json").write_text(json.dumps(res, indent=1)); print(json.dumps(res, indent=1))

def build(tag):
    C = catalogs(); E = load_emb(); bm = {s: BM25Tables(C[s][0]) for s in C}; S = set(json.loads((OUT / "sample.json").read_text()))
    reqs = []; man = {}
    for q in questions():
        if q["id"] not in S: continue
        T = C[q["db"]][0]; g = gold_set(q, C)
        for cond, sel in selections(q, C, E, bm, "QE").items():
            ctx = serialize_context({t: T[t] for t in sel}); p = build_prompt(q["question"], ctx, "mysql", q["evidence"])
            cid = f"{tag}b_{q['id']}__{cond}"
            m = set_metrics(set(sel), g, C[q["db"]][1]) if cond != "B0" else {"covering": True, "recall": 1.0, "join_safe": True}
            man[cid] = {"id": q["id"], "split": q["split"], "db": q["db"], "cond": cond, "covering": bool(m["covering"]), "recall": float(m["recall"]),
                        "join_safe": bool(m["join_safe"]), "ctx_o200k": ntok(ctx), "tables": sel if cond != "B0" else None}
            reqs.append({"custom_id": cid, "params": {"system": p["system"], "messages": [{"role": "user", "content": p["user"]}], "max_tokens": 1024}})
    reqs.sort(key=lambda r: (man[r["custom_id"]]["cond"] == "B0", r["custom_id"]))
    (OUT / f"requests_{tag}.jsonl").write_text("".join(json.dumps(r) + "\n" for r in reqs))
    (OUT / f"manifest_{tag}.json").write_text(json.dumps(man))
    print(len(reqs), Counter(v["cond"] for v in man.values()), {c: sum(v["covering"] for v in man.values() if v["cond"] == c) for c in ("B2NH", "DENSE", "HYB", "DRLD")},
          "max ctx", max(v["ctx_o200k"] for v in man.values()))

def text_of(d):
    try: return d["result"]["message"]["content"][0]["text"]
    except Exception: return None

def score(tag, files, outdir):
    C = catalogs(); man = json.loads((OUT / f"manifest_{tag}.json").read_text()); Q = {q["id"]: q for q in questions()}
    R = {}; reqs = {json.loads(l)["custom_id"]: json.loads(l) for l in open(OUT / f"requests_{tag}.jsonl")}
    for fn in files:
        for l in open(fn):
            if l.strip(): d = json.loads(l); R[d["custom_id"]] = d
    gold = {}; recs = []; pend = []
    for cid, m in man.items():
        if cid not in R: continue
        q = Q[m["id"]]; T = C[q["db"]][0]
        if q["id"] not in gold: gold[q["id"]] = gold_rows(q)[0]
        raw = text_of(R[cid]); g = gold[q["id"]]
        # plain: extract + read-only execution only
        sql = extract_sql(raw, "mysql", check_functions=False) if raw else None
        r = dict(m, custom_id=cid, setup=m["cond"], pred_sql=sql)
        if sql is None: r["outcome"] = "unparseable"
        else:
            c = conn(q["db"])
            try: rows = execute_readonly(c, sql, "mysql", 30000, check_functions=False); r["outcome"] = "delivered_correct" if rows_equal(rows, g) else "delivered_incorrect"
            except Exception as e: r["outcome"] = "exec_error"; r["error"] = f"{type(e).__name__}: {e}"[:300]
            finally: c.close()
        recs.append(r)
        # B3: admission + typing + one repair turn
        def attempt(text):
            s = extract_sql(text, "mysql", check_functions=False) if text else None
            if s is None: return "unparseable", "no single admissible SQL statement in response", None, None
            c = conn(q["db"])
            try: res = process_candidate(c, s, T, set(), "mysql", timeout_ms=30000, plan_gate="off")
            finally: c.close()
            if res.get("executed"): return "executed", None, res.get("rows"), s
            st = "exec_error" if str(res.get("reason", "")).startswith("DB error") else "rejected"
            return st, res.get("reason"), None, s
        st, reason, rows, s = attempt(raw)
        b3 = dict(m, custom_id=cid, setup=m["cond"] + "+B3", initial_stage=st, first_reason=(reason or "")[:300], n_repairs=0)
        if st != "executed":
            rid = cid.replace(f"__{m['cond']}", f"__{m['cond']}__r1")
            msgs = reqs[cid]["params"]["messages"] + [{"role": "assistant", "content": raw or ""}, {"role": "user", "content": repair_turn(reason)}]
            if rid in R:
                st, reason, rows, s = attempt(text_of(R[rid])); b3["n_repairs"] = 1
            else:
                pend.append({"custom_id": rid, "params": {"system": reqs[cid]["params"]["system"], "messages": msgs, "max_tokens": 1024}}); b3["repair_pending"] = True
        b3["pred_sql"] = s; b3["final_stage"] = st
        b3["outcome"] = ("delivered_correct" if rows_equal(rows, g) else "delivered_incorrect") if st == "executed" else {"unparseable": "unparseable", "exec_error": "exec_error"}.get(st, "rejected")
        recs.append(b3)
    o = ROOT / outdir; o.mkdir(parents=True, exist_ok=True)
    (o / "records.jsonl").write_text("".join(json.dumps(r, default=str) + "\n" for r in recs))
    (o / "pending_repairs.jsonl").write_text("".join(json.dumps(d) + "\n" for d in pend))
    summ = defaultdict(Counter)
    for r in recs: summ[r["setup"]]["n"] += 1; summ[r["setup"]][r["outcome"]] += 1
    print(json.dumps({"pending_repairs": len(pend), **{k: dict(v, ex=round(v["delivered_correct"] / v["n"], 3)) for k, v in sorted(summ.items())}}, indent=1))

if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("cmd"); ap.add_argument("--tag", default="q14")
    ap.add_argument("--results", nargs="*", default=[]); ap.add_argument("--out", default=None); a = ap.parse_args()
    {"sample": sample, "embedin": embedin, "recall": recall}.get(a.cmd, lambda: None)()
    if a.cmd == "build": build(a.tag)
    if a.cmd == "score": score(a.tag, a.results, a.out)
