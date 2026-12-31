#!/usr/bin/env python3
"""BIRD-XL control contexts (paper Section 3.2): oracle, padded oracle, random subset.

NOT YET RUN IN THIS ARTIFACT. Reconstructed from the paper. The paper gives
approximate lengths (oracle about 104 schema tokens; padded oracle about 462
against dense 438) but not the padding seed. This script uses seed 0 and pads
with random non-gold tables until the context reaches the dense context length
for that question. A later real run must freeze the seed with the raw outputs.

  python3 scripts/bird_xl_controls.py build --tag q14
  python3 scripts/bird_xl_controls.py score --tag q14 --results <raw.jsonl> --out ...
"""
import argparse
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import bird_xl as BX  # noqa: E402
import bird_xl_followup as F  # noqa: E402
from drl.context import serialize_context  # noqa: E402
from drl.routers import ntok  # noqa: E402

CONDS = ("ORACLE", "ORACLEPAD", "RANDOM")
SEED = 0


def build(tag):
    T, G, _ = F.load_catalog()
    names = list(T)
    E, M = F.load_embeddings(names)
    reqs, man = [], {}
    for q in F.sample_questions():
        dense = F.dense_rank(names, M, E, q["i"])[: F.K]
        gold = sorted(F.gold_tables_qualified(q, T))
        dense_tok = ntok(serialize_context({t: T[t] for t in dense}))
        rng = random.Random(f"{SEED}:{q['i']}")
        variants = {
            "ORACLE": gold,
            "ORACLEPAD": F.pad_to_tokens(gold, [t for t in names if t not in gold], T, dense_tok, rng),
            "RANDOM": F.random_subset_to_tokens(T, names, dense_tok, random.Random(f"{SEED}:rand:{q['i']}")),
        }
        gold_set = set(gold)
        for cond, sel in variants.items():
            packed = F.sql_request(f"{tag}ctl_{q['i']}__{cond}", q["question"], q.get("evidence"), sel, T)
            ctx = packed.pop("_ctx")
            m = F.covering_metrics(sel, gold_set, G)
            man[packed["custom_id"]] = {
                "i": q["i"], "db": q["db"], "cond": cond, "covering": m["covering"],
                "recall": m["recall"], "n_tables": len(sel), "ctx_o200k": ntok(ctx),
                "dense_ctx_o200k": dense_tok,
            }
            reqs.append(packed)
    F.write_jsonl(F.OUT / f"requests_{tag}_controls.jsonl", reqs)
    (F.OUT / f"manifest_{tag}_controls.json").write_text(json.dumps({
        "status": "NOT YET RUN", "seed": SEED, "items": man,
    }))
    print(len(reqs), "control requests. NOT YET RUN.")


def score(tag, files, outdir):
    orig = F.OUT / f"manifest_{tag}.json"
    alt = F.OUT / f"manifest_{tag}_controls.json"
    if not alt.exists():
        raise SystemExit(f"missing {alt}; run build first")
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
    if a.cmd == "build":
        build(a.tag)
    elif a.cmd == "score":
        score(a.tag, a.results, a.out or f"results/bird_xl/scored_{a.tag}_controls")
    else:
        raise SystemExit("cmd must be build or score")
