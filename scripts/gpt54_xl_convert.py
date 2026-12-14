#!/usr/bin/env python3
"""OpenAI Batch raw lines -> Anthropic-batch-shaped lines that bird_xl.py score reads. usage: gpt54_xl_convert.py out.jsonl raw1 raw2 ..."""
import json, sys
out = open(sys.argv[1], "w"); n = bad = 0
for fn in sys.argv[2:]:
    for l in open(fn):
        if not l.strip(): continue
        d = json.loads(l); r = d.get("response") or {}; b = r.get("body") or {}
        if r.get("status_code") == 200 and b.get("choices"):
            txt = b["choices"][0]["message"].get("content") or ""; u = b.get("usage", {})
            res = {"type": "succeeded", "message": {"content": [{"type": "text", "text": txt}],
                   "usage": {"input_tokens": u.get("prompt_tokens", 0), "output_tokens": u.get("completion_tokens", 0)},
                   "stop_reason": b["choices"][0].get("finish_reason")}}
        else: res = {"type": "errored", "error": {"type": "api_error"}}; bad += 1
        out.write(json.dumps({"custom_id": d["custom_id"], "result": res}) + "\n"); n += 1
print(n, "lines;", bad, "non-200")
