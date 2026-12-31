#!/usr/bin/env python3
"""Offline reproduction of Table 5 (tab:firm), excluding Holm-adjusted p-values.

Routed hint-free B3 (k=10) minus B0+checks on the 1,000-question suite.
Holm values require the full family of 31 suite and BIRD dev tests and are not
computed here. No model calls.

Usage, from the repository root:
  python3 scripts/table5_reproduce.py --output results/table5/table5.json
"""
import argparse
import itertools
import json
import math
from collections import defaultdict
from pathlib import Path

import numpy as np

PAIRS = {
    "claude": ("results/claude/k10/b3nh_pg/records.jsonl", "B3"),
    "gpt54": ("results/gpt54/b3nh_pg/records.jsonl", "B3"),
    "q14": ("results/allowlist_fix/q14/records.jsonl", "B3NH"),
    "q7": ("results/q7/suite/records.jsonl", "B3NH"),
}


def load(path, setup):
    data = {}
    with open(path) as f:
        for line in f:
            r = json.loads(line)
            if r.get("setup") == setup:
                if r["qid"] in data:
                    raise ValueError(f"Duplicate question {r['qid']} in {path}")
                data[r["qid"]] = r
    return data


def phi(x):
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def quantiles(values):
    return [float(x) for x in np.quantile(values, [0.05, 0.95])]


def inside(ci, margin):
    return bool(ci[0] > -margin and ci[1] < margin)


def analyze(a, b, iterations=10000):
    if set(a) != set(b):
        raise ValueError("Baseline and routed runs have different question sets")
    q = sorted(a)
    n = len(q)
    diff = []
    clusters = defaultdict(list)
    for x in q:
        if a[x]["schema"] != b[x]["schema"]:
            raise ValueError(f"Schema mismatch for {x}")
        v = int(b[x]["outcome"] == "delivered_correct") - int(
            a[x]["outcome"] == "delivered_correct"
        )
        diff.append(v)
        clusters[a[x]["schema"]].append(v)
    base_only = diff.count(-1)
    routed_only = diff.count(1)
    discordant = base_only + routed_only
    mcnemar = (
        min(
            1.0,
            2
            * sum(math.comb(discordant, k) for k in range(min(base_only, routed_only) + 1))
            / 2**discordant,
        )
        if discordant
        else 1.0
    )
    names = sorted(clusters)
    sums = np.array([sum(clusters[k]) for k in names])
    counts = np.array([len(clusters[k]) for k in names])
    observed = abs(int(sums.sum()))
    flips = list(itertools.product([-1, 1], repeat=len(names)))
    signflip = sum(
        abs(sum(s * int(v) for s, v in zip(signs, sums))) >= observed for signs in flips
    ) / len(flips)

    d = sum(diff) / n
    se = math.sqrt(max(discordant - (routed_only - base_only) ** 2 / n, 1e-12)) / n
    rng = np.random.default_rng(0)
    boot = rng.multinomial(
        n,
        [base_only / n, (n - discordant) / n, routed_only / n],
        size=iterations,
    )
    qci = quantiles((boot[:, 2] - boot[:, 0]) / n)
    ix = rng.integers(0, len(names), size=(iterations, len(names)))
    cci = quantiles(sums[ix].sum(axis=1) / counts[ix].sum(axis=1))

    out = {
        "n": n,
        "gap_points": d * 100,
        "base_only_correct": base_only,
        "routed_only_correct": routed_only,
        "mcnemar_p": mcnemar,
        "schema_differences": {k: int(v) for k, v in zip(names, sums)},
        "schema_signflip_p": signflip,
        "ci90_question": [x * 100 for x in qci],
        "ci90_schema": [x * 100 for x in cci],
        "equivalence": {},
    }
    for points in (2, 3):
        margin = points / 100
        p = max(1 - phi((d + margin) / se), phi((d - margin) / se))
        out["equivalence"][str(points)] = {
            "tost_p": p,
            "question_rule": bool(p < 0.05 and inside(qci, margin)),
            "schema_rule": inside(cci, margin),
        }
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--repo", type=Path, default=Path(__file__).resolve().parents[1])
    ap.add_argument("--output", type=Path)
    args = ap.parse_args()
    result = {}
    for model, (path, setup) in PAIRS.items():
        a = load(args.repo / "results/b0_checks/scored" / model / "records.jsonl", "B3")
        b = load(args.repo / path, setup)
        result[model] = analyze(a, b)
    text = json.dumps(result, indent=2) + "\n"
    if args.output:
        args.output.write_text(text)
    else:
        print(text, end="")


if __name__ == "__main__":
    main()
