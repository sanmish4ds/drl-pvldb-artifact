#!/usr/bin/env python3
"""Exact-request-set cost estimate for claude-sonnet-5-5 (no network, no API key).
Builds every round-1 request exactly as the runner/batch backend would send it, counts tokens
(o200k), and applies per-setup Claude/o200k calibration ratios from
results/cost/calibration_counts.json (produced on the Mac mini by count_tokens, a FREE endpoint)
when present. Prices (docs.anthropic.com, fetched 2026-11-20): standard $2/$10 per MTok in/out,
Message Batches $1/$5 per MTok. No caching assumed (B0 prefix caching noted separately).
Writes results/cost/requests_*.jsonl (batch-format params), calibration_sample.jsonl, cost_estimate.json"""
import glob
import json
import random
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))
from drl.backends import AnthropicBatchBackend, GenRequest  # noqa: E402
from drl.context import serialize_context  # noqa: E402
from drl.prompts import build_prompt, repair_turn  # noqa: E402
from drl.routers import ntok, drl_route, gold_tables  # noqa: E402
from drl.runner import RunConfig, build_round1  # noqa: E402
from drl.suite import load_questions, load_schemas  # noqa: E402

PRICE = {"standard": (2.0, 10.0), "batch": (1.0, 5.0)}
OUT = ROOT / "results" / "cost"
BE = AnthropicBatchBackend(model="claude-sonnet-5-5", effort="low", max_tokens=1024)
FENCE = 8  # ```sql\n ... \n``` and stop overhead (o200k)


def frozen_claude_output_tokens():
    m = {}
    for f in glob.glob(str(ROOT / "_import/experiments/results/esq_tier*_anthropic_*_compare_*.json")):
        for r in json.load(open(f))["model_results"]:
            m[r["id"]] = ntok(r.get("pred_sql") or "") + FENCE
    return m


def bird_requests():
    from router_recall import bird_items  # noqa: E402
    items, _ = bird_items()
    reqs = []
    for i, it in enumerate(items):
        T, G = it["tables"], it["graph"]
        ctx = {"B0": serialize_context(T),
               "B2": serialize_context({t: T[t] for t in drl_route(T, G, (it["question"] + " " + (it.get("evidence") or "")), None, 5)}),
               "ORACLE": serialize_context({t: T[t] for t in sorted(it["gold"])})}
        for s, c in ctx.items():
            p = build_prompt(it["question"], c, "sqlite", it.get("evidence"))
            reqs.append(GenRequest(f"bird{i}__{s}", p["system"], [{"role": "user", "content": p["user"]}], 1024,
                                   meta={"setup": s, "o200k_input": ntok(p["system"]) + ntok(p["user"]), "out_est": None}))
    dev = json.load(open(ROOT / "_import/data/bird_data/dev.json"))
    out_by_i = [ntok(q["SQL"]) + FENCE for q in dev]
    for r in reqs:
        r.meta["out_est"] = out_by_i[int(r.custom_id[4:].split("__")[0])]
    return reqs


def cost(inp, out, mode):
    pi, po = PRICE[mode]
    return inp / 1e6 * pi + out / 1e6 * po


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    cal_path = OUT / "calibration_counts.json"
    cal = json.loads(cal_path.read_text()) if cal_path.exists() else None
    qs = load_questions("postgres")
    sch = load_schemas("postgres")
    paired, _ = build_round1(qs, sch, RunConfig())
    fo = frozen_claude_output_tokens()
    for r in paired:
        r.meta["out_est"] = fo.get(r.meta["qid"], 40)
    bird = bird_requests()
    # calibration sample: 10 per (suite, setup) and 10 per BIRD setup, fixed seed
    rng = random.Random(1201)
    by = defaultdict(list)
    for r in paired:
        by["suite|" + r.meta["setup"]].append(r)
    for r in bird:
        by["bird|" + r.meta["setup"]].append(r)
    with (OUT / "calibration_sample.jsonl").open("w") as f:
        for k in sorted(by):
            for r in rng.sample(by[k], 10):
                f.write(json.dumps({"stratum": k, "custom_id": r.custom_id, "o200k_input": r.meta["o200k_input"],
                                    "params": BE.params(r)}) + "\n")
    for name, reqs in (("paired_suite_round1", paired), ("bird_dev", bird)):
        BE.write_batch_file(reqs, OUT / f"requests_{name}.jsonl")

    def ratio(stratum):
        if not cal:
            return None
        return cal["ratios"].get(stratum, cal["ratios"].get("overall"))

    out_ratio = (cal or {}).get("output_ratio_assumed", 1.0)
    res = {"model": "claude-sonnet-5-5", "prices_per_mtok": PRICE, "calibrated": bool(cal),
           "note": "o200k counts are exact for the built requests; Claude counts = o200k * per-setup count_tokens ratio"}
    runs = {}
    for name, reqs in (("a_paired_suite_7setup", paired), ("b_bird_dev_B0_B2_ORACLE", bird)):
        per = defaultdict(lambda: {"requests": 0, "in_o200k": 0, "out_est_o200k": 0, "max_out": 0})
        for r in reqs:
            s = ("suite|" if name.startswith("a") else "bird|") + r.meta["setup"]
            p = per[s]
            p["requests"] += 1
            p["in_o200k"] += r.meta["o200k_input"]
            p["out_est_o200k"] += r.meta["out_est"]
            p["max_out"] += 1024
        tot = {"requests": 0, "in": 0, "out": 0, "out_max": 0}
        for s, p in per.items():
            k = ratio(s) or 1.0
            p["in_claude"] = round(p["in_o200k"] * k)
            p["out_claude_est"] = round(p["out_est_o200k"] * out_ratio * k)
            p["ratio"] = k
            for mode in PRICE:
                p[f"cost_{mode}"] = round(cost(p["in_claude"], p["out_claude_est"], mode), 4)
            tot["requests"] += p["requests"]; tot["in"] += p["in_claude"]; tot["out"] += p["out_claude_est"]; tot["out_max"] += p["max_out"]
        if name.startswith("a"):
            # B3 repairs: one repair turn for the fraction failing middleware; base = frozen Claude Sonnet 4.5
            # non-executing rate on this suite (150/1000), with a 25% sensitivity bound.
            b2 = [r for r in reqs if r.meta["setup"] == "B2"]
            k = ratio("suite|B2") or 1.0
            per_rep_in = sum(r.meta["o200k_input"] + r.meta["out_est"] + ntok(repair_turn("x" * 120)) for r in b2) / len(b2) * k
            per_rep_out = sum(r.meta["out_est"] for r in b2) / len(b2) * k
            for label, rate in (("repairs_15pct", 0.15), ("repairs_25pct", 0.25)):
                n = round(rate * len(b2))
                per["suite|B3_" + label] = {"requests": n, "in_claude": round(n * per_rep_in), "out_claude_est": round(n * per_rep_out),
                                            **{f"cost_{m}": round(cost(n * per_rep_in, n * per_rep_out, m), 4) for m in PRICE}}
            rep = per["suite|B3_repairs_15pct"]
            tot["requests"] += rep["requests"]; tot["in"] += rep["in_claude"]; tot["out"] += rep["out_claude_est"]
        tot.update({f"cost_{m}": round(cost(tot["in"], tot["out"], m), 2) for m in PRICE})
        tot.update({f"cost_{m}_if_every_output_hit_max_tokens": round(cost(tot["in"], tot["out_max"], m), 2) for m in PRICE})
        runs[name] = {"per_setup": dict(per), "total": tot}
    res["runs"] = runs
    res["grand_total"] = {m: round(sum(r["total"][f"cost_{m}"] for r in runs.values()), 2) for m in PRICE}
    (OUT / "cost_estimate.json").write_text(json.dumps(res, indent=1))
    print(json.dumps({k: v["total"] for k, v in runs.items()} | {"grand_total": res["grand_total"], "calibrated": bool(cal)}, indent=1))


if __name__ == "__main__":
    main()
