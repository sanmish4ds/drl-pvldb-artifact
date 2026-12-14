#!/usr/bin/env python3
"""CRUSH4SQL-style baseline on BIRD-XL (our REIMPLEMENTATION, not the authors' code; Kothyari et al., EMNLP 2023).
Step 1 (hallucinate): the generator LLM (here Qwen2.5-7B) is asked for a minimal schema that could answer the
question; each hallucinated table (name + columns) is one segment.  Step 2 (retrieve): segments and real tables are
embedded with bge-m3 (same model/text template as the dense baseline); we pick k=10 real tables greedily maximising
collective coverage  sum_seg max_{t in S} cos(seg, t)  plus the question-table cosine (tie-break / question as an
extra segment). CRUSH retrieves columns and uses an entropy-guided budgeted objective; we work at table level with a
plain coverage objective. Nothing is tuned on the evaluation questions.
  python scripts/bird_xl_crush.py halluc   -> results/bird_xl/requests_crush_halluc.jsonl
  python scripts/bird_xl_crush.py segments --halluc results_crush_halluc.jsonl -> results/bird_xl/crush_segments.jsonl (texts to embed)
  python scripts/bird_xl_crush.py build --emb crush_seg_emb.jsonl  -> requests_cr_xl.jsonl + manifest_cr.json"""
import argparse, gzip, json, re, sys
from pathlib import Path
import numpy as np
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT / "src")); sys.path.insert(0, str(ROOT / "scripts"))
import bird_xl as BX  # noqa
from merged_catalog import merged_catalog, bird_questions  # noqa
from drl.context import serialize_context  # noqa
from drl.prompts import build_prompt  # noqa
from drl.routers import gold_tables, ntok, set_metrics  # noqa
SYS = ("You are a database designer. Hallucinate a minimal relational schema that is sufficient to answer the user's "
       "question with SQL. Output only the schema, one table per line, in the form table_name(column1, column2, ...). "
       "Use at most 5 tables.")
def items():
    ids = sorted({v['i'] for v in json.loads((BX.OUT / 'manifest_q7.json').read_text())['items'].values()})
    allq = {q['i']: q for q in bird_questions()}
    return [allq[i] for i in ids]
sp = lambda s: s.replace("_", " ").strip()
def parse(txt):
    segs = []
    for m in re.finditer(r"([A-Za-z_][\w\.]*)\s*\(([^)]*)\)", txt or ""):
        tb = m.group(1).split(".")[-1]; cols = [c.strip().split()[0] for c in m.group(2).split(",") if c.strip()]
        segs.append(f"table {sp(tb)} with columns: {', '.join(sp(c) for c in cols)}")
    return segs[:5]
def main():
    ap = argparse.ArgumentParser(); ap.add_argument("cmd"); ap.add_argument("--halluc"); ap.add_argument("--emb"); a = ap.parse_args()
    if a.cmd == "halluc":
        out = []
        for q in items():
            u = "Question: " + q["question"] + ("\nEvidence: " + q["evidence"] if q.get("evidence") else "")
            out.append({"custom_id": f"crh_{q['i']}", "params": {"system": SYS, "messages": [{"role": "user", "content": u}], "max_tokens": 300}})
        (BX.OUT / "requests_crush_halluc.jsonl").write_text("".join(json.dumps(r) + "\n" for r in out)); print(len(out)); return
    H = {}
    for l in open(a.halluc):
        d = json.loads(l)
        if d["result"]["type"] == "succeeded": H[int(d["custom_id"][4:])] = d["result"]["message"]["content"][0]["text"]
    if a.cmd == "segments":
        out = [{"id": f"S|{i}|{j}", "text": s} for i, t in sorted(H.items()) for j, s in enumerate(parse(t))]
        (BX.OUT / "crush_segments.jsonl").write_text("".join(json.dumps(r) + "\n" for r in out))
        print(len(out), "segments;", sum(1 for t in H.values() if not parse(t)), "questions with none"); return
    T, G, _ = merged_catalog(); names = list(T); E = {}
    with gzip.open(ROOT / "results/dense/embeddings_bge_m3.jsonl.gz", "rt") as f:
        for l in f:
            d = json.loads(l)
            if d["id"].startswith(("T|merged|", "Q|bird|")):
                v = np.asarray(d["emb"], dtype=np.float32); E[d["id"]] = v / (np.linalg.norm(v) + 1e-12)
    S = {}
    for l in open(a.emb):
        d = json.loads(l); v = np.asarray(d["emb"], dtype=np.float32); i = int(d["id"].split("|")[1])
        S.setdefault(i, []).append(v / (np.linalg.norm(v) + 1e-12))
    M = np.stack([E[f"T|merged|{t}"] for t in names]); man, reqs = {}, []
    for q in items():
        segs = S.get(q["i"], []) + [E[f"Q|bird|{q['i']}"]]
        C = np.stack(segs) @ M.T                     # segments x tables
        sel, best = [], np.full(len(segs), -1.0)
        for _ in range(10):
            gain = np.maximum(C, best[:, None]).sum(0) - best.sum()
            gain[[names.index(t) for t in sel]] = -1e9
            j = int(np.argmax(gain + 1e-6 * C[-1])); sel.append(names[j]); best = np.maximum(best, C[:, j])
        try: gold = {f"{q['db']}.{t}" for t in gold_tables(q["sql"], "sqlite")} & set(T)
        except Exception: gold = set()
        ctx = serialize_context({t: T[t] for t in sel}); p = build_prompt(q["question"], ctx, "sqlite", q.get("evidence"))
        m = set_metrics(set(sel), gold, G); cid = f"crx_{q['i']}__CRUSH"
        man[cid] = {"i": q["i"], "db": q["db"], "cond": "CRUSH", "covering": bool(m["covering"]), "recall": float(m["recall"]),
                    "n_tables": len(sel), "n_segments": len(segs) - 1, "ctx_o200k": ntok(ctx), "prompt_o200k": ntok(p["system"] + "\n" + p["user"])}
        reqs.append({"custom_id": cid, "params": {"system": p["system"], "messages": [{"role": "user", "content": p["user"]}], "max_tokens": 1024}})
    (BX.OUT / "requests_cr_xl.jsonl").write_text("".join(json.dumps(r) + "\n" for r in reqs))
    (BX.OUT / "manifest_cr.json").write_text(json.dumps({"items": man}))
    n = len(man); print(n, "covering", sum(v["covering"] for v in man.values()) / n, "recall", sum(v["recall"] for v in man.values()) / n,
          "ctx", sum(v["ctx_o200k"] for v in man.values()) / n)
if __name__ == "__main__":
    main()
