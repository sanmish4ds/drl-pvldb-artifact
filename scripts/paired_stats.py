#!/usr/bin/env python3
"""Paired statistics for the claude-sonnet-5-5 runs: EX + Wilson CI per setup, exact McNemar and
paired-bootstrap 95% CI for Delta-EX, and EX conditional on router coverage (retention vs accuracy).
  python scripts/paired_stats.py results/claude/paired_pg/records.jsonl results/claude/bird/records.jsonl"""
import json
import math
import random
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))


def wilson(k, n, z=1.96):
    if not n:
        return [None, None]
    p = k / n
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return [(c - h) / d, (c + h) / d]


def mcnemar(a, b):
    """a,b: dict qid->bool. Exact two-sided binomial on discordant pairs."""
    ks = sorted(set(a) & set(b))
    x = sum(a[k] and not b[k] for k in ks)
    y = sum(b[k] and not a[k] for k in ks)
    n = x + y
    if n == 0:
        return x, y, 1.0
    # log-space exact tail
    lt = [math.lgamma(n + 1) - math.lgamma(i + 1) - math.lgamma(n - i + 1) - n * math.log(2) for i in range(min(x, y) + 1)]
    m = max(lt)
    p = min(1.0, 2 * math.exp(m) * sum(math.exp(v - m) for v in lt))
    return x, y, p


def boot(a, b, B=5000, seed=0):
    ks = sorted(set(a) & set(b))
    rng = random.Random(seed)
    d = [int(b[k]) - int(a[k]) for k in ks]
    n = len(d)
    st = sorted(sum(d[rng.randrange(n)] for _ in range(n)) / n for _ in range(B))
    return [st[int(.025 * B)], st[int(.975 * B) - 1]]


def analyze(recs, key, pairs, cov_fn=None):
    by = defaultdict(dict)
    full = defaultdict(dict)
    for r in recs:
        if r["outcome"] == "gold_error":
            continue
        by[r["setup"]][r[key]] = r["outcome"] == "delivered_correct"
        full[r["setup"]][r[key]] = r
    out = {"per_setup": {}, "paired": {}, "coverage_vs_ex": {}}
    for s, m in by.items():
        k, n = sum(m.values()), len(m)
        oc = Counter(full[s][q]["outcome"] for q in m)
        out["per_setup"][s] = {"n": n, "ex": k / n, "ex_wilson95": wilson(k, n), "outcomes": dict(oc),
                               "invalid_column": sum(bool(full[s][q].get("invalid_column")) for q in m),
                               "invalid_column_any_attempt": sum(bool(full[s][q].get("invalid_column_any_attempt", full[s][q].get("invalid_column"))) for q in m),
                               "repaired": sum(bool(full[s][q].get("repaired")) for q in m),
                               "abstained": sum(bool(full[s][q].get("abstain")) for q in m),
                               "tie_tolerant_used": sum(bool(full[s][q].get("tie_tolerant_used")) for q in m),
                               "input_tokens": sum(full[s][q].get("input_tokens_api") or full[s][q].get("input_tokens") or 0 for q in m),
                               "output_tokens": sum(full[s][q].get("output_tokens_api") or full[s][q].get("output_tokens") or 0 for q in m)}
    for a, b in pairs:
        if a in by and b in by:
            x, y, p = mcnemar(by[a], by[b])
            ks = set(by[a]) & set(by[b])
            if not ks:
                continue
            out["paired"][f"{b} vs {a}"] = {"n": len(ks), "delta_ex": (sum(by[b][k] for k in ks) - sum(by[a][k] for k in ks)) / len(ks),
                                             "boot95": boot(by[a], by[b]), f"{a}_only": x, f"{b}_only": y, "mcnemar_p": p}
    if cov_fn:
        for s in by:
            cv = defaultdict(list)
            for q, ok in by[s].items():
                c = cov_fn(full[s][q])
                if c is not None:
                    cv["covering" if c else "not_covering"].append(ok)
            out["coverage_vs_ex"][s] = {k: {"n": len(v), "ex": sum(v) / len(v)} for k, v in cv.items() if v}
    return out


def abstain_flag(recs, raw_path):
    if not raw_path.exists():
        return
    raw = {}
    for l in open(raw_path):
        d = json.loads(l)
        raw[d["custom_id"]] = d.get("raw_text") or ""
    for r in recs:
        t = raw.get(f"{r['qid']}__{r['setup'] if r['setup'] != 'B3' else 'B2'}", "")
        r["abstain"] = r["outcome"] == "unparseable" and "```" not in t


def main():
    suite = [json.loads(l) for l in open(sys.argv[1])]
    abstain_flag(suite, Path(sys.argv[1]).parent / "raw_responses.jsonl")
    pairs = [("B0", "B2"), ("B0", "B1"), ("B2", "LEX"), ("B2", "B2NH"), ("B2", "ORACLE"), ("B2", "B3"), ("B0", "B3"),
             ("B0", "ORACLE"), ("LEX", "B2NH")]
    res = {"suite": analyze(suite, "qid", pairs, lambda r: r["route"]["covering"] if r["setup"] not in ("B0", "ORACLE") else None)}
    # router retention vs accuracy: join-column retention buckets for B2/B2NH/LEX
    rv = defaultdict(lambda: defaultdict(list))
    for r in suite:
        if r["setup"] in ("B1", "LEX", "B2", "B2NH", "B3") and r["outcome"] != "gold_error":
            jt = r["route"]["join_cols_total"]
            b = "no_join" if jt == 0 else ("all_join_cols" if r["route"]["join_cols_retained"] == jt else "missing_join_cols")
            rv[r["setup"]][b].append(r["outcome"] == "delivered_correct")
            rv[r["setup"]]["recall=" + ("1" if r["route"]["recall"] == 1 else "<1")].append(r["outcome"] == "delivered_correct")
    res["suite"]["retention_vs_ex"] = {s: {k: {"n": len(v), "ex": sum(v) / len(v)} for k, v in d.items()} for s, d in rv.items()}
    if len(sys.argv) > 2:
        bird = [json.loads(l) for l in open(sys.argv[2])]
        from router_recall import bird_items  # covering for B2 (q+evidence route, as prompted)
        from drl.routers import drl_route
        items, _ = bird_items()
        cov = {}
        for i, it in enumerate(items):
            sel = set(drl_route(it["tables"], it["graph"], (it["question"] + " " + (it.get("evidence") or "")), None, 5))
            cov[i] = it["gold"] <= sel
        for r in bird:
            r["qid"] = r["i"]
        res["bird"] = analyze(bird, "qid", [("B0", "B2"), ("B0", "ORACLE"), ("B2", "ORACLE")],
                              lambda r: cov[r["i"]] if r["setup"] == "B2" else None)
    out = ROOT / "results/claude/paired_stats.json"
    out.write_text(json.dumps(res, indent=1))
    print(json.dumps(res, indent=1)[:6000])


if __name__ == "__main__":
    main()
