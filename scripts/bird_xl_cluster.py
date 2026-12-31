#!/usr/bin/env python3
"""Clustered BIRD-XL tests by database (paper Table 8).

Reads frozen scored records only. Draws are pooled by averaging each
question's correctness across the supplied record files.

  python3 scripts/bird_xl_cluster.py results/bird_xl/scored_q14/records.jsonl
  python3 scripts/bird_xl_cluster.py results/bird_xl/scored_q7/records.jsonl
  python3 scripts/bird_xl_cluster.py results/bird_xl/scored_q7_gpt54/records.jsonl

Writes results/bird_xl/cluster_<stem>.json. Claude's three BIRD-XL draws are
not in this repository, so this script cannot reproduce Claude's Table 8 rows.
"""
import json
import random
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
B = 10000
SEED = 0
PAIRS = (("DENSE", "B0"), ("DRLD", "B0"))


def load(paths):
    by_draw = []
    for p in paths:
        S = defaultdict(dict)
        db = {}
        for line in open(p):
            r = json.loads(line)
            S[r["cond"]][r["i"]] = r["outcome"] == "delivered_correct"
            db[r["i"]] = r["db"]
        by_draw.append((S, db))
    return by_draw


def pooled(by_draw, cond):
    ids = set.intersection(*(set(S[cond]) for S, _ in by_draw if cond in S))
    out = {}
    for i in ids:
        out[i] = sum(S[cond][i] for S, _ in by_draw) / len(by_draw)
    db = by_draw[0][1]
    return out, db


def cluster_boot(delta_by_db, rng):
    dbs = list(delta_by_db)
    stats = []
    for _ in range(B):
        sample = [delta_by_db[dbs[rng.randrange(len(dbs))]] for _ in dbs]
        stats.append(sum(sample) / len(sample))
    stats.sort()
    return [stats[int(0.025 * B)], stats[int(0.975 * B) - 1]]


def sign_flip_p(delta_by_db):
    dbs = list(delta_by_db)
    obs = abs(sum(delta_by_db[d] for d in dbs))
    n = len(dbs)
    hits = 0
    total = 1 << n
    for mask in range(total):
        s = 0.0
        for j, d in enumerate(dbs):
            s += delta_by_db[d] if (mask >> j) & 1 else -delta_by_db[d]
        if abs(s) + 1e-15 >= obs:
            hits += 1
    return hits / total


def analyze(paths):
    draws = load(paths)
    rows = []
    for routed, base in PAIRS:
        if any(routed not in S or base not in S for S, _ in draws):
            continue
        A, db = pooled(draws, routed)
        C, _ = pooled(draws, base)
        ids = sorted(set(A) & set(C))
        # Paper: flip the sign of each database's summed difference.
        by = defaultdict(float)
        n_by = defaultdict(int)
        for i in ids:
            by[db[i]] += A[i] - C[i]
            n_by[db[i]] += 1
        mean_by_db = {d: by[d] / n_by[d] for d in by}
        point = sum(A[i] - C[i] for i in ids) / len(ids)
        up = sum(mean_by_db[d] > 0 for d in mean_by_db)
        down = sum(mean_by_db[d] < 0 for d in mean_by_db)
        tie = len(mean_by_db) - up - down
        rng = random.Random(SEED)
        rows.append({
            "routed": routed, "base": base, "n": len(ids), "n_db": len(mean_by_db),
            "delta": point, "ci95_cluster": cluster_boot(mean_by_db, rng),
            "signflip_p": sign_flip_p(dict(by)),
            "up_tie_down": [up, tie, down],
        })
    return rows


if __name__ == "__main__":
    paths = sys.argv[1:]
    if not paths:
        raise SystemExit(__doc__)
    rows = analyze(paths)
    tag = Path(paths[0]).parent.name
    out = ROOT / "results/bird_xl" / f"cluster_{tag}.json"
    out.write_text(json.dumps({"files": paths, "rows": rows}, indent=1))
    print(json.dumps(rows, indent=1))
    print("wrote", out)
