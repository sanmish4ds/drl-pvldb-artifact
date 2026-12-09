#!/usr/bin/env python3
"""Build k=10 batch requests (no network): suite B2 + B2NH, BIRD B2 (question+evidence routing, as the k=5 run).
First rebuilds the k=5 B2/B2NH/BIRD-B2 requests and asserts they equal the submitted files byte for byte."""
import json, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src")); sys.path.insert(0, str(ROOT / "scripts"))
import drl.routers as R  # noqa
import drl.runner as RUN  # noqa
from drl.backends import AnthropicBatchBackend, GenRequest  # noqa
from drl.context import serialize_context  # noqa
from drl.prompts import build_prompt  # noqa
from drl.suite import load_questions, load_schemas  # noqa
from router_recall import bird_items  # noqa
BE = AnthropicBatchBackend(model="claude-sonnet-5-5", effort="low", max_tokens=1024)
OUT = ROOT / "results/claude/k10"
_orig = R.build_contexts

def suite_reqs(k):
    RUN.build_contexts = lambda *a, **kw: _orig(*a, **{**kw, "k": k})
    reqs, _ = RUN.build_round1(load_questions("postgres"), load_schemas("postgres"), RUN.RunConfig(setups=("B2", "B2NH")))
    return reqs

def bird_reqs(k):
    items, _ = bird_items()
    out = []
    for i, it in enumerate(items):
        T, G = it["tables"], it["graph"]
        c = serialize_context({t: T[t] for t in R.drl_route(T, G, it["question"] + " " + (it.get("evidence") or ""), None, k)})
        p = build_prompt(it["question"], c, "sqlite", it.get("evidence"))
        out.append(GenRequest(f"bird{i}__B2", p["system"], [{"role": "user", "content": p["user"]}], 1024,
                              meta={"setup": "B2", "o200k_input": R.ntok(p["system"]) + R.ntok(p["user"]), "ctx_o200k": R.ntok(c)}))
    return out

def lines(reqs, prefix=""):
    return [json.dumps({"custom_id": prefix + r.custom_id, "params": BE.params(r)}) for r in reqs]

sub_s = {json.loads(l)["custom_id"]: l.rstrip("\n") for l in open(ROOT / "results/cost/requests_paired_suite_round1.jsonl")}
sub_b = {json.loads(l)["custom_id"]: l.rstrip("\n") for l in open(ROOT / "results/cost/requests_bird_dev.jsonl")}
s5, b5 = suite_reqs(5), bird_reqs(5)
ms = sum(sub_s[json.loads(l)["custom_id"]] == l for l in lines(s5)); mb = sum(sub_b[json.loads(l)["custom_id"]] == l for l in lines(b5))
print("k=5 reproduction: suite", ms, "/", len(s5), " bird", mb, "/", len(b5))
assert ms == len(s5) and mb == len(b5)
s10, b10 = suite_reqs(10), bird_reqs(10)
with open(OUT / "requests_k10_suite.jsonl", "w") as f:
    f.write("\n".join(lines(s10, "k10_")) + "\n")
with open(OUT / "requests_k10_bird.jsonl", "w") as f:
    f.write("\n".join(lines(b10, "k10_")) + "\n")
est = {}
for name, rq, base in (("suite", s10, s5), ("bird", b10, b5)):
    est[name] = {"requests": len(rq), "o200k_in_k10": sum(r.meta["o200k_input"] for r in rq),
                 "o200k_in_k5": sum(r.meta["o200k_input"] for r in base)}
print(json.dumps(est, indent=1))
json.dump(est, open(OUT / "build_meta.json", "w"), indent=1)
