#!/usr/bin/env python3
"""Light network-only Message Batches client for the Mac mini (no inference, no DB work).
The key is read in-process from an env file and never printed or logged.
  python3.12 anthropic_batch_client.py submit  <env> <requests.jsonl> <out_meta.json>
  python3.12 anthropic_batch_client.py status  <env> <batch_id> <out_meta.json>
  python3.12 anthropic_batch_client.py results <env> <batch_id> <out_results.jsonl>
requests.jsonl lines: {"custom_id": ..., "params": {...}} (built + cost-checked on the box)."""
import json, sys, urllib.request

API = "https://api.anthropic.com/v1/messages/batches"
FORBIDDEN = {"temperature", "top_p", "top_k"}


def key_from(envp):
    for line in open(envp):
        if line.strip().startswith("ANTHROPIC_API_KEY="):
            return line.split("=", 1)[1].strip().strip('"').strip("'")
    sys.exit("ANTHROPIC_API_KEY not found")


def call(key, method, url, body=None):
    req = urllib.request.Request(url, method=method, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"x-api-key": key, "anthropic-version": "2023-06-01",
                                          "content-type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=600) as r:
            return r.read()
    except urllib.error.HTTPError as e:
        sys.exit(f"HTTP {e.code}: {e.read().decode()[:800]}")


def summary(d):
    return {k: d.get(k) for k in ("id", "processing_status", "request_counts", "created_at", "ended_at", "expires_at")}


def main():
    cmd, envp = sys.argv[1], sys.argv[2]
    key = key_from(envp)
    if cmd == "submit":
        reqs = [json.loads(l) for l in open(sys.argv[3]) if l.strip()]
        for r in reqs:
            bad = FORBIDDEN & set(r["params"])
            if bad or r["params"].get("model") != "claude-sonnet-5-5":
                sys.exit(f"refusing: {r['custom_id']} model/params {bad}")
        d = json.loads(call(key, "POST", API, {"requests": reqs}))
        json.dump(summary(d), open(sys.argv[4], "w"), indent=1)
        print(json.dumps(summary(d)))
    elif cmd == "status":
        d = json.loads(call(key, "GET", f"{API}/{sys.argv[3]}"))
        json.dump(summary(d) | {"results_url": d.get("results_url")}, open(sys.argv[4], "w"), indent=1)
        print(json.dumps(summary(d)))
    elif cmd == "results":
        d = json.loads(call(key, "GET", f"{API}/{sys.argv[3]}"))
        if d.get("processing_status") != "ended":
            sys.exit(f"not ended: {d.get('processing_status')}")
        raw = call(key, "GET", d["results_url"])
        open(sys.argv[4], "wb").write(raw)          # raw, verbatim, before any parsing
        print(json.dumps({"bytes": len(raw), "lines": raw.count(b"\n")}))
    else:
        sys.exit("unknown command")


if __name__ == "__main__":
    main()
