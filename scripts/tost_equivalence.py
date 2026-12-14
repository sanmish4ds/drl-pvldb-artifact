#!/usr/bin/env python3
"""TOST (two one-sided tests) equivalence analysis for every paired 'no difference' claim, on the frozen records.
Paired binary outcomes; difference d = EX(B) - EX(A) with the paired (McNemar) variance
se = sqrt(b + c - (b - c)^2 / n) / n (b, c discordant counts). TOST rejects non-equivalence at alpha = 0.05 when the
90% CI lies inside [-margin, +margin]. Margins: 2 and 3 EX points (pre-stated here, not tuned). Normal approximation;
also reports an exact-sign check of the 90% CI via paired bootstrap (B=10000, seed 0).
  python scripts/tost_equivalence.py -> results/tost_equivalence.json"""
import json, math, random, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
def Phi(x): return 0.5 * (1 + math.erf(x / math.sqrt(2)))
def load(p, remap=None):
    d = {}
    for l in open(ROOT / p):
        r = json.loads(l); s = (remap or {}).get(r["setup"], r["setup"])
        d.setdefault(s, {})[r["qid"]] = r["outcome"] == "delivered_correct"
    return d
def tost(A, B, margins=(0.02, 0.03), seed=0):
    q = sorted(set(A) & set(B)); n = len(q)
    b = sum(A[x] and not B[x] for x in q); c = sum(B[x] and not A[x] for x in q)
    d = (c - b) / n; se = math.sqrt(max(b + c - (c - b) ** 2 / n, 1e-12)) / n
    rng = random.Random(seed); diffs = [B[x] - A[x] for x in q]; bs = []
    for _ in range(10000):
        s = 0
        for _ in range(n): s += diffs[rng.randrange(n)]
        bs.append(s / n)
    bs.sort(); ci90 = (bs[500], bs[9499])
    out = {"n": n, "A_only": b, "B_only": c, "delta": d, "ci90_normal": (d - 1.645 * se, d + 1.645 * se), "ci90_boot": ci90}
    for m in margins:
        p_low = 1 - Phi((d + m) / se); p_up = Phi((d - m) / se)
        out[f"tost_p_margin{int(m*100)}"] = max(p_low, p_up)
        out[f"equivalent_margin{int(m*100)}"] = max(p_low, p_up) < 0.05 and ci90[0] > -m and ci90[1] < m
    return out
q14 = load("results/allowlist_fix/q14/records.jsonl"); q7 = load("results/q7/suite/records.jsonl")
son0 = load("results/claude/paired_pg_final/records.jsonl"); sonnh = load("results/claude/k10/b3nh_pg/records.jsonl")
g0 = load("results/gpt54/paired_pg/records.jsonl"); gnh = load("results/gpt54/b3nh_pg/records.jsonl")
drop = {"t1a-0217"}  # gold times out on the rescoring box (gpt-5.4 rows); dropped from gpt comparisons only
gf = lambda m: {k: v for k, v in m.items() if k not in drop}
R = {
 "Qwen14B: B3NH@10 vs B0": tost(q14["B0"], q14["B3NH"]),
 "Qwen7B: B3NH@10 vs B0": tost(q7["B0"], q7["B3NH"]),
 "Sonnet: B3NH@10 vs B0": tost(son0["B0"], sonnh["B3"]),
 "gpt-5.4: B3NH@10 vs B0": tost(gf(g0["B0"]), gf(gnh["B3"])),
 "B0: gpt-5.4 vs Sonnet": tost(gf(son0["B0"]), gf(g0["B0"])),
 "B3NH@10: gpt-5.4 vs Sonnet": tost(gf(sonnh["B3"]), gf(gnh["B3"])),
}
(ROOT / "results/tost_equivalence.json").write_text(json.dumps(R, indent=1))
for k, v in R.items():
    print(f"{k:28s} n={v['n']} d={v['delta']*100:+.1f} ci90=[{v['ci90_boot'][0]*100:+.1f},{v['ci90_boot'][1]*100:+.1f}] "
          f"TOST p(2pt)={v['tost_p_margin2']:.3f} eq2={v['equivalent_margin2']} p(3pt)={v['tost_p_margin3']:.3f} eq3={v['equivalent_margin3']}")
