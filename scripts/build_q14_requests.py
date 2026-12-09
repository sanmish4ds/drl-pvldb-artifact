#!/usr/bin/env python3
"""Build local-model (Ollama) request files from the EXACT prompts already sent to claude-sonnet-5-5
(no rebuilding: same system/user text). ids are prefixed q14_. Order: suite (B0, B2NH@10 per question),
BIRD (B0, B2@10 hint-free+evidence per question), then suite B2@10 (hint-boosted). Also writes a smoke slice."""
import json, random
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "results/q14"
def rd(p): return {json.loads(l)["custom_id"]: json.loads(l) for l in open(ROOT / p)}
s5 = rd("results/cost/requests_paired_suite_round1.jsonl"); b5 = rd("results/cost/requests_bird_dev.jsonl")
s10 = rd("results/claude/k10/requests_k10_suite.jsonl"); b10 = rd("results/claude/k10/requests_k10_bird.jsonl")
def slim(d, cid):
    p = d["params"]; return {"custom_id": "q14_" + cid, "params": {"system": p["system"], "messages": p["messages"], "max_tokens": p["max_tokens"]}}
qids = [k[:-4] for k in s5 if k.endswith("__B0")]
nb = sum(1 for k in b5 if k.endswith("__B0"))
suite = [x for q in qids for x in (slim(s5[f"{q}__B0"], f"{q}__B0"), slim(s10[f"k10_{q}__B2NH"], f"{q}__B2NH"))]
bird = [x for i in range(nb) for x in (slim(b5[f"bird{i}__B0"], f"bird{i}__B0"), slim(b10[f"k10_bird{i}__B2"], f"bird{i}__B2"))]
suite_b2 = [slim(s10[f"k10_{q}__B2"], f"{q}__B2") for q in qids]
allr = suite + bird + suite_b2
with open(OUT / "requests_q14_all.jsonl", "w") as f:
    for r in allr: f.write(json.dumps(r) + "\n")
rng = random.Random(2014)
sq = rng.sample(qids, 10); bi = rng.sample(range(nb), 5)
smoke = [r for r in suite if r["custom_id"].rsplit("__", 1)[0][4:] in sq] + [r for r in bird if int(r["custom_id"][8:].split("__")[0]) in bi]
with open(OUT / "requests_q14_smoke.jsonl", "w") as f:
    for r in smoke: f.write(json.dumps(r) + "\n")
print(len(qids), nb, len(suite), len(bird), len(suite_b2), len(allr), "smoke", len(smoke))
