#!/usr/bin/env python3
"""Shared helpers for the Dec 25 BIRD-XL follow-up experiments.

NOT YET RUN IN THIS ARTIFACT. These helpers reconstruct the paper's
database-first, LLMSEL / LLMSEL-fill, control-context, and check+repair
procedures from the paper text and the existing BIRD-XL scripts. They do
not contain, and must not be used to invent, result numbers.

Used by:
  scripts/bird_xl_dbfirst.py
  scripts/bird_xl_llmsel.py
  scripts/bird_xl_controls.py
  scripts/bird_xl_repair.py
"""
from __future__ import annotations

import gzip
import json
import random
import re
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

from dense_baselines import drl_dense  # noqa: E402
from drl.context import serialize_context  # noqa: E402
from drl.prompts import build_prompt  # noqa: E402
from drl.routers import BM25Tables, gold_tables, ntok, set_metrics  # noqa: E402
from merged_catalog import bird_questions, merged_catalog  # noqa: E402

OUT = ROOT / "results/bird_xl"
K = 10
SHORTLIST = 50
TABLE_RE = re.compile(r"[A-Za-z0-9_]+\.[A-Za-z0-9_]+")


def require_bird():
    bird = ROOT / "data/bird/dev_20240627"
    missing = [p for p in (bird / "dev.json", bird / "dev_tables.json") if not p.exists()]
    if missing:
        raise SystemExit(
            "BIRD dev is not in this checkout. Download it with legacy/download_bird_dev.py "
            "and place it under data/bird/. Missing: " + ", ".join(str(p) for p in missing)
        )


def sample_ids():
    """Same 500-question sample as bird_xl.py, read from the frozen manifest."""
    man = OUT / "manifest_q7.json"
    if not man.exists():
        raise SystemExit("missing results/bird_xl/manifest_q7.json")
    return sorted({v["i"] for v in json.loads(man.read_text())["items"].values()})


def load_catalog():
    require_bird()
    T, G, origin = merged_catalog()
    return T, G, origin


def load_embeddings(names):
    E = {}
    path = ROOT / "results/dense/embeddings_bge_m3.jsonl.gz"
    with gzip.open(path, "rt") as f:
        for line in f:
            d = json.loads(line)
            if d["id"].startswith(("T|merged|", "Q|bird|")):
                v = np.asarray(d["emb"], dtype=np.float32)
                E[d["id"]] = v / (np.linalg.norm(v) + 1e-12)
    missing = [t for t in names if f"T|merged|{t}" not in E]
    if missing:
        raise SystemExit(f"embeddings missing for {len(missing)} merged tables, e.g. {missing[0]}")
    M = np.stack([E[f"T|merged|{t}"] for t in names])
    return E, M


def questions_by_id():
    require_bird()
    return {q["i"]: q for q in bird_questions()}


def sample_questions():
    qs = questions_by_id()
    return [qs[i] for i in sample_ids()]


def question_text(q):
    return (q["question"] + " " + (q.get("evidence") or "")).strip()


def dense_rank(names, M, E, qid):
    key = f"Q|bird|{qid}"
    if key not in E:
        raise SystemExit(f"missing question embedding {key}")
    s = M @ E[key]
    return [names[j] for j in np.lexsort((np.array(names), -s))]


def db_of(table):
    return table.split(".", 1)[0]


def tables_of_db(tables, db):
    return [t for t in tables if db_of(t) == db]


def pick_db_dense(dense_ranking):
    """DB-dense: the database that owns the table closest to the question."""
    return db_of(dense_ranking[0])


def pick_db_keyword(bm25_ranking):
    """DB-keyword: the database that owns the top BM25 table."""
    return db_of(bm25_ranking[0])


def gold_tables_qualified(q, catalog_tables):
    try:
        gold = {f"{q['db']}.{t}" for t in gold_tables(q["sql"], "sqlite")} & set(catalog_tables)
    except Exception:
        gold = set()
    return gold


def covering_metrics(sel, gold, graph):
    if not sel:
        return {"covering": False, "recall": 0.0}
    m = set_metrics(set(sel), gold, graph)
    return {"covering": bool(m["covering"]), "recall": float(m["recall"])}


def sql_request(custom_id, question, evidence, tables, catalog):
    ctx = serialize_context({t: catalog[t] for t in tables})
    p = build_prompt(question, ctx, "sqlite", evidence)
    return {
        "custom_id": custom_id,
        "params": {
            "system": p["system"],
            "messages": [{"role": "user", "content": p["user"]}],
            "max_tokens": 1024,
        },
        "_ctx": ctx,
    }


def write_jsonl(path, rows):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w") as f:
        for r in rows:
            f.write(json.dumps(r) + "\n")


def shortlist_drld(graph, dense, n=SHORTLIST):
    """Top-n tables from DRL over dense (same closure as bird_xl.py, larger cap)."""
    return drl_dense(graph, dense, k=n)


def serialize_shortlist(catalog, tables):
    """Paper: shortlist written as database.table with columns, sorted by name."""
    return serialize_context({t: catalog[t] for t in tables})


def llmsel_prompt(question, evidence, shortlist_text):
    """Reconstructed selector prompt. The paper does not quote the exact wording."""
    system = (
        "You select tables for a SQLite question.\n"
        "Return a JSON list of table names from the shortlist, most useful first.\n"
        "Use only names that appear in the shortlist. Pick at most 10 tables. No SQL. No prose."
    )
    user = question.strip()
    if evidence:
        user += f"\n\nEvidence: {evidence.strip()}"
    user += "\n\nShortlist:\n" + shortlist_text.strip()
    user += "\n\nReturn only a JSON list of table names."
    return {"system": system, "user": user}


def parse_table_picks(text, allowed, cap=K):
    """Keep allowed database.table names in the model's order, at most `cap`."""
    if not text:
        return []
    allowed = set(allowed)
    seen = []
    for m in TABLE_RE.findall(text):
        name = m.lower()
        # catalog keys are lower case
        hit = name if name in allowed else next((a for a in allowed if a.lower() == name), None)
        if hit and hit not in seen:
            seen.append(hit)
        if len(seen) >= cap:
            break
    return seen


def llmsel_tables(picks, drld_top10):
    """LLMSEL: the model's picks, or DRL-over-dense top 10 if none matched."""
    return list(picks) if picks else list(drld_top10)


def llmsel_fill_tables(picks, drld_order, cap=K):
    """LLMSEL-fill: start from the picks, fill up to `cap` in DRL-over-dense order."""
    sel = list(picks)
    for t in drld_order:
        if len(sel) >= cap:
            break
        if t not in sel:
            sel.append(t)
    return sel[:cap]


def pad_to_tokens(base, candidates, catalog, target_tokens, rng):
    """Add random unused tables until the serialized context is at least target_tokens."""
    sel = list(base)
    pool = [t for t in candidates if t not in sel]
    rng.shuffle(pool)
    for t in pool:
        tok = ntok(serialize_context({x: catalog[x] for x in sel}))
        if tok >= target_tokens:
            break
        sel.append(t)
    return sel


def random_subset_to_tokens(catalog, names, target_tokens, rng):
    pool = list(names)
    rng.shuffle(pool)
    sel = []
    for t in pool:
        sel.append(t)
        if ntok(serialize_context({x: catalog[x] for x in sel})) >= target_tokens:
            break
    return sel


def request_row(custom_id, prompt, max_tokens=1024):
    return {
        "custom_id": custom_id,
        "params": {
            "system": prompt["system"],
            "messages": [{"role": "user", "content": prompt["user"]}],
            "max_tokens": max_tokens,
        },
    }
