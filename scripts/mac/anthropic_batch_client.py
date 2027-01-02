#!/usr/bin/env python3
"""Local stand-in for the former hosted Message Batches client.

Hosted batch submit/status/results are gone. This script runs the same request
JSONL sequentially against LOCAL_LLM_URL with LOCAL_LLM_TOKEN.
  python3 anthropic_batch_client.py <requests.jsonl> <out_results.jsonl> [--model NAME]
Old submit/status/results verbs print a short note and exit 2.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from local_batch_runner import main as run_local  # noqa: E402

_HOSTED = {"submit", "status", "results"}


def main():
    if len(sys.argv) > 1 and sys.argv[1] in _HOSTED:
        sys.exit("hosted Message Batches calls were removed; run: "
                 "python3 anthropic_batch_client.py <requests.jsonl> <out_results.jsonl>")
    run_local(sys.argv[1:])


if __name__ == "__main__":
    main()
