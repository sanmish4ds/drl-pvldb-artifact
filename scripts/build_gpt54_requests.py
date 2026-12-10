#!/usr/bin/env python3
"""Build gpt-5.4 Batch API requests (no network) from the SAME prompts as the claude-sonnet-5-5 runs:
B0 and ORACLE from the k=5 round-1 request file, hint-free router at k=10 (B2NH@10) from the k=10 file.
Prompts (system + user) are copied verbatim; only the envelope differs. custom_ids are kept so replay works.
  python scripts/build_gpt54_requests.py [--pilot N]   -> results/gpt54/requests_gpt54{,_pilot}.jsonl + cost_estimate.json"""
import argparse, json, random
from pathlib import Path
import tiktoken
ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "results/gpt54"
MODEL = "gpt-5.4"
PRICE_IN, PRICE_OUT = 1.25, 7.50          # USD / 1M tokens, Batch API, short context (checked Nov 29 2026)
enc = tiktoken.get_encoding("o200k_base")

def body(params, effort):
    return {"model": MODEL, "max_completion_tokens": params["max_tokens"], "reasoning_effort": effort,
            "messages": [{"role": "system", "content": params["system"]}] + params["messages"]}

def load():
    rows = []
    for l in open(ROOT / "results/cost/requests_paired_suite_round1.jsonl"):
        d = json.loads(l)
        if d["custom_id"].endswith(("__B0", "__ORACLE")):
            rows.append(d)
    for l in open(ROOT / "results/claude/k10/requests_k10_suite.jsonl"):
        d = json.loads(l)
        if d["custom_id"].endswith("__B2NH"):
            rows.append(d)
    return rows

def tokens(p):
    return len(enc.encode(p["system"])) + sum(len(enc.encode(m["content"])) for m in p["messages"]) + 8 * (1 + len(p["messages"]))

if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--pilot", type=int, default=0)
    ap.add_argument("--effort", default="none"); a = ap.parse_args()
    rows = load()
    if a.pilot:
        qids = sorted({r["custom_id"].split("__")[0].removeprefix("k10_") for r in rows})
        pick = set(random.Random(0).sample(qids, a.pilot))
        rows = [r for r in rows if r["custom_id"].split("__")[0].removeprefix("k10_") in pick]
    name = "requests_gpt54_pilot.jsonl" if a.pilot else "requests_gpt54.jsonl"
    with open(OUT / name, "w") as f:
        for r in rows:
            f.write(json.dumps({"custom_id": r["custom_id"], "method": "POST", "url": "/v1/chat/completions",
                                "body": body(r["params"], a.effort)}) + "\n")
    tin = sum(tokens(r["params"]) for r in rows)
    by = {}
    for r in rows:
        s = r["custom_id"].split("__")[1]; by.setdefault(s, [0, 0]); by[s][0] += 1; by[s][1] += tokens(r["params"])
    est = {"requests": len(rows), "input_tokens_o200k": tin, "by_setup": by, "effort": a.effort,
           "output_tokens_assumed_per_call": 150}
    est["cost_usd_input"] = tin / 1e6 * PRICE_IN
    est["cost_usd_output_at_150"] = len(rows) * 150 / 1e6 * PRICE_OUT
    est["cost_usd_total_estimate"] = est["cost_usd_input"] + est["cost_usd_output_at_150"]
    json.dump(est, open(OUT / ("cost_estimate_pilot.json" if a.pilot else "cost_estimate.json"), "w"), indent=1)
    print(json.dumps(est, indent=1))
