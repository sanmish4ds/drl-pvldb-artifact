#!/usr/bin/env python3
"""Local stand-in for the former hosted OpenAI Batch client.

Hosted models/submit/status/results are gone. This script runs the same request
JSONL sequentially against LOCAL_LLM_URL with LOCAL_LLM_TOKEN.
  python3 openai_batch_client.py <requests.jsonl> <out_results.jsonl> [--model NAME]
Old models/submit/status/results verbs print a short note and exit 2.
OpenAI-shaped lines ({custom_id, body.messages}) and params-shaped lines are both accepted.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from local_batch_runner import main as run_local  # noqa: E402

_HOSTED = {"models", "submit", "status", "results"}


def main():
    if len(sys.argv) > 1 and sys.argv[1] in _HOSTED:
        sys.exit("hosted Batch API calls were removed; run: "
                 "python3 openai_batch_client.py <requests.jsonl> <out_results.jsonl>")
    run_local(sys.argv[1:])


if __name__ == "__main__":
    main()
