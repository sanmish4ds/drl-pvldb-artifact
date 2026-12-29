#!/usr/bin/env python3
"""Database-first tests on BIRD-XL (paper Section 3.3, Table 9, and the DB rows of Table 10).

NOT YET RUN IN THIS ARTIFACT. Reconstructed from the paper and existing BIRD-XL
scripts. Do not invent EX numbers. After a real run, freeze raw responses under
results/bird_xl/ and score them; until then this script only builds requests.

A picker chooses one of the 177 merged databases. The model then sees every
table of that database (about 7 on average).

  DB-dense    database that owns the table closest to the question by bge-m3 cosine
  DB-keyword  database that owns the top BM25 table
  DB-gold     the question's gold database (ceiling; uses the label)

  python3 scripts/bird_xl_dbfirst.py build --tag q14
      -> results/bird_xl/requests_<tag>_dbfirst.jsonl
         results/bird_xl/manifest_<tag>_dbfirst.json
  python3 scripts/bird_xl_dbfirst.py score --tag q14 --results <raw.jsonl> --out results/bird_xl/scored_<tag>_dbfirst

Scoring reuses bird_xl.py (SQLite, set match). Check+repair is scripts/bird_xl_repair.py.
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import bird_xl as BX  # noqa: E402
import bird_xl_followup as F  # noqa: E402
from drl.routers import BM25Tables, ntok  # noqa: E402

CONDS = ("DBDENSE", "DBKW", "DBGOLD")


def build(tag):
    T, G, origin = F.load_catalog()
    names = list(T)
    E, M = F.load_embeddings(names)
    bm = BM25Tables(T)
    reqs, man = [], {}
    for q in F.sample_questions():
        text = F.question_text(q)
        dense = F.dense_rank(names, M, E, q["i"])
        keyword = bm.rank(text)
        gold = F.gold_tables_qualified(q, T)
        picks = {
            "DBDENSE": F.pick_db_dense(dense),
            "DBKW": F.pick_db_keyword(keyword),
            "DBGOLD": q["db"],
        }
        for cond, db in picks.items():
            sel = F.tables_of_db(names, db)
            packed = F.sql_request(f"{tag}db_{q['i']}__{cond}", q["question"], q.get("evidence"), sel, T)
            ctx = packed.pop("_ctx")
            m = F.covering_metrics(sel, gold, G)
            man[packed["custom_id"]] = {
                "i": q["i"], "db": q["db"], "cond": cond, "picked_db": db,
                "right_db": db == q["db"], "covering": m["covering"], "recall": m["recall"],
                "n_tables": len(sel), "ctx_o200k": ntok(ctx),
                "prompt_o200k": ntok(packed["params"]["system"] + "\n" + packed["params"]["messages"][0]["content"]),
            }
            reqs.append(packed)
    F.OUT.mkdir(parents=True, exist_ok=True)
    F.write_jsonl(F.OUT / f"requests_{tag}_dbfirst.jsonl", reqs)
    (F.OUT / f"manifest_{tag}_dbfirst.json").write_text(json.dumps({
        "status": "NOT YET RUN",
        "n_tables": len(T),
        "items": man,
    }))
    print(len(reqs), "requests;", {c: sum(v["cond"] == c for v in man.values()) for c in CONDS})
    print("right-db rate DBDENSE",
          sum(v["right_db"] for v in man.values() if v["cond"] == "DBDENSE") / max(1, sum(v["cond"] == "DBDENSE" for v in man.values())))
    print("NOT YET RUN: generate with scripts/mac/ollama_runner.py, then score.")


def score(tag, files, outdir):
    """Score with the BIRD-XL harness. Manifest must be the dbfirst manifest."""
    orig = BX.OUT / f"manifest_{tag}.json"
    alt = F.OUT / f"manifest_{tag}_dbfirst.json"
    if not alt.exists():
        raise SystemExit(f"missing {alt}; run build first")
    # bird_xl.score reads manifest_<tag>.json; copy the dbfirst manifest to a temp tag file
    backup = None
    if orig.exists():
        backup = orig.read_text()
    orig.write_text(alt.read_text())
    try:
        BX.score(tag, files, outdir)
    finally:
        if backup is None:
            orig.unlink()
        else:
            orig.write_text(backup)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd")
    ap.add_argument("--tag", default="q14")
    ap.add_argument("--results", nargs="*", default=[])
    ap.add_argument("--out", default=None)
    a = ap.parse_args()
    if a.cmd == "build":
        build(a.tag)
    elif a.cmd == "score":
        score(a.tag, a.results, a.out or f"results/bird_xl/scored_{a.tag}_dbfirst")
    else:
        raise SystemExit("cmd must be build or score")
