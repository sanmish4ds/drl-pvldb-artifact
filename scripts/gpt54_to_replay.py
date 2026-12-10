#!/usr/bin/env python3
"""Convert raw OpenAI Batch output (verbatim, kept) into the Message-Batches result shape the ReplayBackend and
all scorers already consume. Text, token usage and stop reason are copied; nothing is edited.
  python scripts/gpt54_to_replay.py raw1.jsonl [raw2.jsonl ...] > replay.jsonl"""
import json, sys
STOP = {"stop": "end_turn", "length": "max_tokens"}
for fn in sys.argv[1:]:
    for l in open(fn):
        if not l.strip(): continue
        d = json.loads(l); r = d.get("response") or {}
        if d.get("error") or r.get("status_code") != 200:
            res = {"type": "errored", "error": d.get("error") or r}
        else:
            b = r["body"]; ch = b["choices"][0]; u = b.get("usage", {})
            res = {"type": "succeeded", "message": {
                "content": [{"type": "text", "text": ch["message"].get("content") or ""}],
                "usage": {"input_tokens": u.get("prompt_tokens"), "output_tokens": u.get("completion_tokens")},
                "stop_reason": STOP.get(ch.get("finish_reason"), ch.get("finish_reason")), "model": b.get("model")}}
        print(json.dumps({"custom_id": d["custom_id"], "result": res}))
