#!/usr/bin/env python3
"""Convert pending repair requests (Message-Batches shape, written by the scorer) into gpt-5.4 Batch API lines.
Same envelope as build_gpt54_requests.py (reasoning_effort none, max_completion_tokens from the request).
  python scripts/gpt54_repairs_to_requests.py pending_repairs.jsonl > requests_gpt54_repairs.jsonl"""
import json, sys
for l in open(sys.argv[1]):
    if not l.strip(): continue
    d = json.loads(l); p = d["params"]
    print(json.dumps({"custom_id": d["custom_id"], "method": "POST", "url": "/v1/chat/completions",
                      "body": {"model": "gpt-5.4", "max_completion_tokens": p["max_tokens"], "reasoning_effort": "none",
                               "messages": [{"role": "system", "content": p["system"]}] + p["messages"]}}))
