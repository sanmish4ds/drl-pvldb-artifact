#!/usr/bin/env python3
"""Texts to embed (local bge-m3 via Ollama) for the dense / hybrid retrieval baselines. $0.
Tables: suite (per schema) and the merged BIRD-dev + Spider catalog (db-qualified). Queries: suite questions,
BIRD dev question + evidence (the text the hint-free router sees). Writes results/dense/embed_inputs.jsonl"""
import json, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT / "src")); sys.path.insert(0, str(ROOT / "scripts"))
from drl.suite import load_questions, load_schemas  # noqa
from merged_catalog import merged_catalog, bird_questions  # noqa
sp = lambda s: s.replace("_", " ")  # noqa: E731
out = []
for owner, si in load_schemas("postgres").items():
    for t, cols in si.tables.items():
        out.append({"id": f"T|suite|{owner}|{t}", "text": f"table {sp(t)} with columns: {', '.join(map(sp, cols))}"})
T, G, origin = merged_catalog()
for t, cols in T.items():
    db, tb = t.split(".", 1)
    out.append({"id": f"T|merged|{t}", "text": f"database {sp(db)}, table {sp(tb)} with columns: {', '.join(map(sp, cols))}"})
for q in load_questions("postgres"):
    out.append({"id": f"Q|suite|{q.id}", "text": q.question})
for it in bird_questions():
    out.append({"id": f"Q|bird|{it['i']}", "text": (it["question"] + " " + (it.get("evidence") or "")).strip()})
with open(ROOT / "results/dense/embed_inputs.jsonl", "w") as f:
    for r in out: f.write(json.dumps(r) + "\n")
print(len(out), "texts;", sum(r["id"].startswith("T|") for r in out), "tables")
