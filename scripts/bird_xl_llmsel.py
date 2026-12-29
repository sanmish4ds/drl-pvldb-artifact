#!/usr/bin/env python3
"""LLMSEL / LLMSEL-fill on BIRD-XL (paper Section 3.4, Table 10).

NOT YET RUN IN THIS ARTIFACT. Reconstructed from the paper and existing
BIRD-XL scripts. The paper does not quote the selector prompt; the prompt
in bird_xl_followup.llmsel_prompt is a reconstruction and is labelled as such.
Do not invent EX numbers.

Procedure:
  1. Show the model the top 50 tables from DRL over dense, as database.table
     with columns, sorted by name.
  2. The model returns a list of table names. Keep at most 10, in that order.
  3. LLMSEL sends only the picked tables, or the DRL-over-dense top 10 if none matched.
  4. LLMSEL-fill starts from the picks and fills up to 10 in DRL-over-dense order.
  5. Both use the unchanged SQL prompt.

  python3 scripts/bird_xl_llmsel.py build-select --tag q14
      -> results/bird_xl/requests_<tag>_llmsel_select.jsonl
  # run the selector (Ollama), then:
  python3 scripts/bird_xl_llmsel.py build-sql --tag q14 --results <select_raw.jsonl>
      -> results/bird_xl/requests_<tag>_llmsel_sql.jsonl
         results/bird_xl/manifest_<tag>_llmsel.json
  python3 scripts/bird_xl_llmsel.py score --tag q14 --results <sql_raw.jsonl> --out ...
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import bird_xl as BX  # noqa: E402
import bird_xl_followup as F  # noqa: E402
from drl.routers import ntok  # noqa: E402
from drl.backends import AnthropicBatchBackend  # noqa: E402


def build_select(tag):
    T, G, _ = F.load_catalog()
    names = list(T)
    E, M = F.load_embeddings(names)
    reqs, man = [], {}
    for q in F.sample_questions():
        dense = F.dense_rank(names, M, E, q["i"])
        short = F.shortlist_drld(G, dense, F.SHORTLIST)
        text = F.serialize_shortlist(T, short)
        prompt = F.llmsel_prompt(q["question"], q.get("evidence"), text)
        cid = f"{tag}sel_{q['i']}__LLMSEL"
        reqs.append(F.request_row(cid, prompt, max_tokens=256))
        man[cid] = {"i": q["i"], "db": q["db"], "shortlist": short, "drld10": F.shortlist_drld(G, dense, F.K)}
    F.write_jsonl(F.OUT / f"requests_{tag}_llmsel_select.jsonl", reqs)
    (F.OUT / f"manifest_{tag}_llmsel_select.json").write_text(json.dumps({
        "status": "NOT YET RUN",
        "prompt_note": "selector prompt reconstructed from the paper; exact original wording is not in the PDF",
        "items": man,
    }))
    print(len(reqs), "selector requests. NOT YET RUN.")


def _raw_text(line):
    be = AnthropicBatchBackend()
    g = be.parse_result(line)
    return g.raw_text or ""


def build_sql(tag, files):
    T, G, _ = F.load_catalog()
    names = list(T)
    E, M = F.load_embeddings(names)
    man_sel = json.loads((F.OUT / f"manifest_{tag}_llmsel_select.json").read_text())["items"]
    qs = F.questions_by_id()
    picks = {}
    for fn in files:
        for line in open(fn):
            if not line.strip():
                continue
            d = json.loads(line)
            if d["custom_id"] not in man_sel:
                continue
            picks[d["custom_id"]] = F.parse_table_picks(_raw_text(d), man_sel[d["custom_id"]]["shortlist"])
    reqs, man = [], {}
    for cid, meta in man_sel.items():
        q = qs[meta["i"]]
        gold = F.gold_tables_qualified(q, T)
        chosen = picks.get(cid, [])
        drld_order = F.shortlist_drld(G, F.dense_rank(names, M, E, q["i"]), F.SHORTLIST)
        variants = {
            "LLMSEL": F.llmsel_tables(chosen, meta["drld10"]),
            "LLMSELFILL": F.llmsel_fill_tables(chosen, drld_order),
        }
        for cond, sel in variants.items():
            packed = F.sql_request(f"{tag}sel_{q['i']}__{cond}", q["question"], q.get("evidence"), sel, T)
            ctx = packed.pop("_ctx")
            m = F.covering_metrics(sel, gold, G)
            man[packed["custom_id"]] = {
                "i": q["i"], "db": q["db"], "cond": cond, "tables": sel, "picks": chosen,
                "covering": m["covering"], "recall": m["recall"], "n_tables": len(sel),
                "ctx_o200k": ntok(ctx),
            }
            reqs.append(packed)
    F.write_jsonl(F.OUT / f"requests_{tag}_llmsel_sql.jsonl", reqs)
    (F.OUT / f"manifest_{tag}_llmsel.json").write_text(json.dumps({"status": "NOT YET RUN", "items": man}))
    print(len(reqs), "SQL requests. NOT YET RUN.")


def score(tag, files, outdir):
    orig = F.OUT / f"manifest_{tag}.json"
    alt = F.OUT / f"manifest_{tag}_llmsel.json"
    if not alt.exists():
        raise SystemExit(f"missing {alt}; run build-sql first")
    backup = orig.read_text() if orig.exists() else None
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
    if a.cmd == "build-select":
        build_select(a.tag)
    elif a.cmd == "build-sql":
        build_sql(a.tag, a.results)
    elif a.cmd == "score":
        score(a.tag, a.results, a.out or f"results/bird_xl/scored_{a.tag}_llmsel")
    else:
        raise SystemExit("cmd must be build-select, build-sql, or score")
