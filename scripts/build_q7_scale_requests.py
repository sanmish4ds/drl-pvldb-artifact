#!/usr/bin/env python3
"""EX vs N (scale isolation with model calls) for the local qwen2.5:7b-instruct run. $0, offline build.
Same 200 questions as the offline scale-isolation figure (scale_isolation.py: rng 20261201 sample of the suite),
same instance generator (make_instance), N in {0, 50, 100, 200, 400}, collide in {0.0, 0.2}, all FK edges visible,
seed 0. Conditions: B0 = whole synthetic catalog (relevant subgraph + N distractors); B2NH = hint-free DRL router
at k=10 (as B2NH@10). Same prompt template (drl-v20-prompt-1, PostgreSQL). B0 prompts whose o200k length
exceeds CTX_BUDGET are not sent (16k num_ctx, 1,024 output tokens) and are recorded in the manifest as over_context.
Writes results/q7/requests_q7_scale.jsonl and results/q7/scale_manifest.json (selected tables, recall, tokens)."""
import json, random, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src")); sys.path.insert(0, str(ROOT / "scripts"))
from scale_isolation import relevant_subgraph, make_instance  # noqa: E402
from drl.context import serialize_context  # noqa: E402
from drl.prompts import build_prompt  # noqa: E402
from drl.routers import drl_route, gold_tables, ntok, set_metrics  # noqa: E402
from drl.suite import load_questions, load_schemas  # noqa: E402
CTX_BUDGET = 14500
GRID_N = (0, 50, 100, 200, 400); GRID_C = (0.0, 0.2); FK = 1.0; SEED = 0; K = 10
sch = load_schemas("postgres")
qs = [q for q in load_questions("postgres") if len(gold_tables(q.gold_sql)) >= 1]
qs = random.Random(20261201).sample(qs, 200)
out = ROOT / "results/q7"; out.mkdir(parents=True, exist_ok=True)
reqs, man = [], {}
for q in qs:
    gold, T, E = relevant_subgraph(q, sch[q.schema])
    for n in GRID_N:
        for pc in GRID_C:
            if n == 0 and pc > 0: continue
            rng = random.Random(f"{q.id}|{n}|{pc}|{FK}|{SEED}")   # string seed: stable without PYTHONHASHSEED
            tables, g = make_instance(gold, T, E, n, pc, FK, rng)
            sel = drl_route(tables, g, q.question, None, K)
            for cond, tabs in (("B0", sorted(tables)), ("B2NH", sorted(sel))):
                ctx = serialize_context({t: tables[t] for t in tabs})
                p = build_prompt(q.question, ctx, "postgres")
                L = ntok(p["system"] + "\n" + p["user"])
                cid = f"q7s_{q.id}__n{n}_c{int(pc*100)}__{cond}"
                m = set_metrics(set(tabs), gold, g)
                man[cid] = {"qid": q.id, "schema": q.schema, "n": n, "collide": pc, "cond": cond, "tables": tabs,
                            "covering": bool(m["covering"]), "recall": float(m["recall"]), "prompt_o200k": L,
                            "over_context": L > CTX_BUDGET}
                if L <= CTX_BUDGET:
                    reqs.append({"custom_id": cid, "params": {"system": p["system"], "messages": [{"role": "user", "content": p["user"]}], "max_tokens": 1024}})
# order: all N=0..100 first (both conditions), then 200, 400, so partial runs still give a usable curve
reqs.sort(key=lambda r: (man[r["custom_id"]]["n"], man[r["custom_id"]]["collide"], r["custom_id"]))
with open(out / "requests_q7_scale.jsonl", "w") as f:
    for r in reqs: f.write(json.dumps(r) + "\n")
(out / "scale_manifest.json").write_text(json.dumps(man))
from collections import Counter
c = Counter((v["n"], v["collide"], v["cond"], v["over_context"]) for v in man.values())
for k in sorted(c): print(k, c[k])
print("requests", len(reqs), "max prompt", max(v["prompt_o200k"] for v in man.values()))
