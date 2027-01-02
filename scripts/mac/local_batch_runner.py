#!/usr/bin/env python3
"""Sequential local generation for request JSONL files (replaces hosted batch APIs).

Reads LOCAL_LLM_URL, LOCAL_LLM_TOKEN, LOCAL_LLM_MODEL. Accepts either envelope:
  {"custom_id", "params": {"system", "messages", "max_tokens"}}
  {"custom_id", "method", "url", "body": {"messages", "max_tokens"|"max_completion_tokens"}}

Writes Message-Batches-shaped results so ReplayBackend and the scorers stay unchanged.
Items whose custom_id already has a succeeded line in the output are skipped (resume).
"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from drl.backends import local_result_line  # noqa: E402
from drl.local_llm import LocalLLMError, complete_chat, local_llm_model  # noqa: E402


def _messages_and_limit(row: dict) -> tuple[list[dict], int]:
    if "params" in row:
        p = row["params"]
        messages = [{"role": "system", "content": p["system"]}] + list(p.get("messages") or [])
        return messages, int(p.get("max_tokens") or 1024)
    body = row.get("body") or {}
    messages = list(body.get("messages") or [])
    limit = body.get("max_tokens") or body.get("max_completion_tokens") or 1024
    return messages, int(limit)


def run(reqp: str, outp: str, model: str | None = None) -> None:
    use_model = (model or "").strip() or local_llm_model()
    done = set()
    if os.path.exists(outp):
        for line in open(outp):
            try:
                d = json.loads(line)
                if d.get("result", {}).get("type") == "succeeded":
                    done.add(d["custom_id"])
            except Exception:
                pass
    reqs = [json.loads(line) for line in open(reqp) if line.strip()]
    todo = [r for r in reqs if r["custom_id"] not in done]
    print(f"{time.strftime('%Y-%m-%d %H:%M:%S')} model={use_model} total={len(reqs)} "
          f"done={len(done)} todo={len(todo)}", flush=True)
    t_start = time.time()
    with open(outp, "a") as f:
        for n, row in enumerate(todo, 1):
            messages, max_tokens = _messages_and_limit(row)
            t0 = time.time()
            try:
                d = complete_chat(messages, max_tokens=max_tokens, temperature=0, seed=7, model=use_model)
                rec = local_result_line(row["custom_id"], d.get("text"),
                                        input_tokens=d.get("input_tokens"), output_tokens=d.get("output_tokens"),
                                        stop_reason=d.get("stop_reason"), model=use_model,
                                        latency_ms=(time.time() - t0) * 1000)
            except LocalLLMError as e:
                rec = local_result_line(row["custom_id"], None, error=str(e), model=use_model,
                                        latency_ms=(time.time() - t0) * 1000)
            f.write(json.dumps(rec) + "\n")
            f.flush()
            if n % 10 == 0 or n == len(todo):
                el = time.time() - t_start
                eta = el / n * (len(todo) - n)
                print(f"{time.strftime('%H:%M:%S')} {n}/{len(todo)} last={row['custom_id']} "
                      f"avg={el / n:.1f}s eta={eta / 3600:.2f}h", flush=True)
    print(time.strftime("%Y-%m-%d %H:%M:%S"), "ALL DONE", flush=True)


def main(argv: list[str] | None = None) -> None:
    a = list(sys.argv[1:] if argv is None else argv)
    model = None
    if "--model" in a:
        i = a.index("--model")
        model = a[i + 1]
        del a[i:i + 2]
    if len(a) != 2:
        sys.exit("usage: local_batch_runner.py <requests.jsonl> <out_results.jsonl> [--model NAME]")
    run(a[0], a[1], model=model)


if __name__ == "__main__":
    main()
