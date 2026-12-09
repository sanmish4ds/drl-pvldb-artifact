#!/usr/bin/env python3
"""Paired 7-setup run. Default backend is the offline fake model ($0).
  python scripts/run_paired_v20.py --backend fake --dialect postgres --out results/paired_fake_pg
  python scripts/run_paired_v20.py --backend ollama --model qwen2.5-coder:7b ...
  python scripts/run_paired_v20.py --backend anthropic-batch --write-batch-only   # builds JSONL, no network
Anthropic submission additionally needs --allow-paid AND env DRL_ALLOW_PAID=1 (owner approval)."""
import argparse
import json
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from drl.backends import AnthropicBatchBackend, FakeBackend, OllamaBackend  # noqa: E402
from drl.runner import RunConfig, build_round1, run_paired  # noqa: E402
from drl.suite import connector, load_questions, load_schemas  # noqa: E402


def noisy_policy(seed=0, p_bad_col=0.15, p_prose=0.05):
    rng = random.Random(seed)

    def pol(r):
        g = r.meta["gold_sql"]
        if "repair_round" in r.meta:
            return f"```sql\n{g}\n```"
        x = rng.random()
        if x < p_prose:
            return f"Here you go:\n```sql\n{g}\n```\n```sql\nSELECT 1\n```"
        if x < p_prose + p_bad_col:
            return "```sql\nSELECT no_such_column_xyz FROM (" + g.rstrip(";") + ") q\n```"
        return f"```sql\n{g}\n```"
    return pol


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--backend", default="fake", choices=["fake", "fake-noisy", "ollama", "anthropic-batch"])
    ap.add_argument("--model", default=None)
    ap.add_argument("--dialect", default="postgres", choices=["postgres", "mysql"])
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--out", default="results/paired_fake_pg")
    ap.add_argument("--plan-gate", default="advisory", choices=["enforce", "advisory", "off"])
    ap.add_argument("--write-batch-only", action="store_true")
    ap.add_argument("--allow-paid", action="store_true")
    a = ap.parse_args()
    qs = load_questions(a.dialect)[: a.limit]
    conn = connector(a.dialect)
    schemas = load_schemas(a.dialect, conn)
    cfg = RunConfig(dialect=a.dialect, plan_gate=a.plan_gate)
    if a.backend == "fake":
        be = FakeBackend()
    elif a.backend == "fake-noisy":
        be = FakeBackend(noisy_policy(), model="fake-noisy")
    elif a.backend == "ollama":
        be = OllamaBackend(a.model or "qwen2.5-coder:7b")
    else:
        be = AnthropicBatchBackend(model=a.model or "claude-sonnet-5-5", allow_paid=a.allow_paid)
    if a.write_batch_only:
        assert isinstance(be, AnthropicBatchBackend)
        reqs, _ = build_round1(qs, schemas, cfg)
        Path(a.out).mkdir(parents=True, exist_ok=True)
        sha = be.write_batch_file(reqs, Path(a.out) / "batch_round1.jsonl")
        print(json.dumps({"requests": len(reqs), "sha256": sha, "file": str(Path(a.out) / "batch_round1.jsonl")}))
        return
    s = run_paired(qs, schemas, be, conn, cfg, a.out)
    print(json.dumps({k: {"n": v["n"], "ex": round(v["ex"], 4), "outcomes": v["outcomes"], "repaired": v["repaired"],
                          "invalid_column": v["invalid_column"], "ctx_tok": round(v["mean_context_tokens_o200k"], 1),
                          "recall": round(v["route"]["gold_table_recall_mean"], 4),
                          "covering": round(v["route"]["all_gold_tables"], 4)} for k, v in s.items()}, indent=1))


if __name__ == "__main__":
    main()
