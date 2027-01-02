#!/usr/bin/env python3
"""Resumable local generation through the token-gated LOCAL_LLM_* endpoint.
  python3 ollama_runner.py <requests.jsonl> <out_results.jsonl> [--model qwen2.5:7b-instruct]
Input lines: {"custom_id", "params": {"system", "messages", "max_tokens"}} (same prompts as the frozen batches).
Output lines mimic Message-Batches results so ReplayBackend/score_bird replay them unchanged:
  {"custom_id", "result": {"type": "succeeded"|"errored", "message": {"content": [{"type":"text","text":...}],
   "usage": {...}, "stop_reason": ...}}, "local": {model, options, latency_ms, finished_at}}
Items whose custom_id already has a succeeded line in the output are skipped (resume).
temperature 0, seed 7. Requires LOCAL_LLM_URL and LOCAL_LLM_TOKEN. The gate does not expose /api/tags."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from local_batch_runner import main  # noqa: E402

if __name__ == "__main__":
    main()
