#!/usr/bin/env python3
"""Table 7 inputs: mean input tokens and median local latency on BIRD-XL.

Reads frozen raw responses only. Writes results/bird_xl/table7_tokens_latency.json.
Claude's BIRD-XL draws are not in this repository, so the Claude columns stay absent.
"""
import json
import statistics
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONDS = ("B0", "DENSE", "DRLD")


def median(xs):
    xs = sorted(xs)
    n = len(xs)
    if not n:
        return None
    return xs[n // 2] if n % 2 else 0.5 * (xs[n // 2 - 1] + xs[n // 2])


def ollama(path):
    tok, lat, first = defaultdict(list), defaultdict(list), {}
    for line in open(path):
        d = json.loads(line)
        cond = d["custom_id"].split("__")[-1]
        if cond not in CONDS:
            continue
        usage = ((d.get("result") or {}).get("message") or {}).get("usage") or {}
        if usage.get("input_tokens") is not None:
            tok[cond].append(usage["input_tokens"])
        ms = (d.get("local") or {}).get("latency_ms")
        if ms is not None:
            lat[cond].append(ms / 1000)
            first.setdefault(cond, ms / 1000)
    return {
        c: {
            "n": len(tok[c]),
            "mean_input_tokens": (sum(tok[c]) / len(tok[c])) if tok[c] else None,
            "median_latency_s": median(lat[c]),
            "first_latency_s": first.get(c),
        }
        for c in CONDS
    }


def gpt54():
    tok = defaultdict(list)
    files = [
        ROOT / "results/gpt54_xl/raw_main.jsonl",
        ROOT / "results/gpt54_xl/raw_main_missing.jsonl",
        ROOT / "results/gpt54_xl/raw_b0_all.jsonl",
    ]
    for path in files:
        if not path.exists():
            continue
        for line in open(path):
            d = json.loads(line)
            cond = d["custom_id"].split("__")[-1]
            if cond not in CONDS:
                continue
            usage = ((d.get("response") or {}).get("body") or {}).get("usage") or {}
            if usage.get("prompt_tokens") is not None:
                tok[cond].append(usage["prompt_tokens"])
    return {c: {"n": len(tok[c]), "mean_input_tokens": (sum(tok[c]) / len(tok[c])) if tok[c] else None} for c in CONDS}


if __name__ == "__main__":
    out = {
        "qwen2.5-7b": ollama(ROOT / "results/bird_xl/results_q7_xl.jsonl"),
        "qwen2.5-14b": ollama(ROOT / "results/bird_xl/results_q14_xl.jsonl"),
        "gpt-5.4_draw1": gpt54(),
        "claude-sonnet-5-5": "NO RAW DATA IN THIS REPOSITORY",
    }
    dest = ROOT / "results/bird_xl/table7_tokens_latency.json"
    dest.write_text(json.dumps(out, indent=1))
    print(json.dumps(out, indent=1))
    print("wrote", dest)
