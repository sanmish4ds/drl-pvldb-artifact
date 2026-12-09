#!/usr/bin/env python3
"""Run on the Mac mini ONLY for calibration: calls Anthropic's FREE /v1/messages/count_tokens
for each line of calibration_sample.jsonl. Never generates, never prints/logs the key.
Usage: python3.12 count_tokens_calibrate.py <sample.jsonl> <path/to/.env> <out.json>"""
import json, sys, time, urllib.request, urllib.error

sample, envp, outp = sys.argv[1:4]
key = None
for line in open(envp):
    if line.strip().startswith("ANTHROPIC_API_KEY="):
        key = line.split("=", 1)[1].strip().strip('"').strip("'")
if not key:
    sys.exit("ANTHROPIC_API_KEY not found in env file")
res = []
for line in open(sample):
    d = json.loads(line)
    p = d["params"]
    body = {k: p[k] for k in ("model", "system", "messages") if k in p}
    if "thinking" in p:
        body["thinking"] = p["thinking"]
    for attempt in range(4):
        req = urllib.request.Request("https://api.anthropic.com/v1/messages/count_tokens", data=json.dumps(body).encode(),
                                     headers={"x-api-key": key, "anthropic-version": "2023-06-01",
                                              "content-type": "application/json"}, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                n = json.loads(r.read())["input_tokens"]
            res.append({"stratum": d["stratum"], "custom_id": d["custom_id"], "o200k_input": d["o200k_input"], "claude_input": n})
            break
        except urllib.error.HTTPError as e:
            msg = e.read().decode()[:300]
            if e.code in (429, 529) and attempt < 3:
                time.sleep(5 * (attempt + 1)); continue
            res.append({"stratum": d["stratum"], "custom_id": d["custom_id"], "error": f"HTTP {e.code}: {msg}"})
            break
    time.sleep(0.7)
json.dump(res, open(outp, "w"), indent=1)
ok = [r for r in res if "claude_input" in r]
print(json.dumps({"n": len(res), "ok": len(ok), "errors": sorted({r["error"][:200] for r in res if "error" in r})[:3]}))
