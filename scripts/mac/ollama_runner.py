#!/usr/bin/env python3
"""Resumable local generation through Ollama (no network beyond localhost, no API keys).
  python3 ollama_runner.py <requests.jsonl> <out_results.jsonl> [--model qwen2.5:14b-instruct]
Input lines: {"custom_id", "params": {"system", "messages", "max_tokens"}} (same prompts as the Claude batches).
Output lines mimic Message-Batches results so the box's ReplayBackend/score_bird replay them unchanged:
  {"custom_id", "result": {"type": "succeeded"|"errored", "message": {"content": [{"type":"text","text":...}],
   "usage": {...}, "stop_reason": ...}}, "local": {model, digest, options, latency_ms, finished_at}}
Items whose custom_id already has a succeeded line in the output are skipped (resume). temperature 0, seed 7, num_ctx 16384 (override with --num-ctx)."""
import json, sys, time, urllib.request, os

URL = "http://localhost:11434"

def main():
    a = sys.argv[1:]
    model = "qwen2.5:14b-instruct"
    if "--model" in a:
        i = a.index("--model"); model = a[i + 1]; del a[i:i + 2]
    num_ctx = 16384
    if "--num-ctx" in a:
        i = a.index("--num-ctx"); num_ctx = int(a[i + 1]); del a[i:i + 2]
    reqp, outp = a
    opts = {"temperature": 0, "seed": 7, "num_ctx": num_ctx}
    tags = json.loads(urllib.request.urlopen(URL + "/api/tags", timeout=30).read())
    digest = next((m.get("digest") for m in tags.get("models", []) if m.get("name") == model), None)
    if digest is None:
        sys.exit("model not installed: " + model)
    done = set()
    if os.path.exists(outp):
        for l in open(outp):
            try:
                d = json.loads(l)
                if d["result"]["type"] == "succeeded": done.add(d["custom_id"])
            except Exception:
                pass
    reqs = [json.loads(l) for l in open(reqp) if l.strip()]
    todo = [r for r in reqs if r["custom_id"] not in done]
    print(f"{time.strftime('%Y-%m-%d %H:%M:%S')} model={model} digest={digest[:12]} total={len(reqs)} done={len(done)} todo={len(todo)}", flush=True)
    t_start = time.time()
    with open(outp, "a") as f:
        for n, r in enumerate(todo, 1):
            p = r["params"]
            body = {"model": model, "stream": False, "keep_alive": "30m",
                    "messages": [{"role": "system", "content": p["system"]}] + p["messages"],
                    "options": dict(opts, num_predict=p.get("max_tokens", 1024))}
            t0 = time.time()
            try:
                req = urllib.request.Request(URL + "/api/chat", data=json.dumps(body).encode(), headers={"content-type": "application/json"})
                d = json.loads(urllib.request.urlopen(req, timeout=1800).read())
                res = {"type": "succeeded", "message": {"content": [{"type": "text", "text": d.get("message", {}).get("content", "")}],
                       "usage": {"input_tokens": d.get("prompt_eval_count"), "output_tokens": d.get("eval_count")},
                       "stop_reason": d.get("done_reason")}}
            except Exception as e:
                res = {"type": "errored", "error": f"{type(e).__name__}: {e}"[:400]}
            lat = (time.time() - t0) * 1000
            f.write(json.dumps({"custom_id": r["custom_id"], "result": res,
                                "local": {"model": model, "digest": digest, "options": opts, "latency_ms": round(lat),
                                          "finished_at": time.strftime("%Y-%m-%dT%H:%M:%S%z")}}) + "\n")
            f.flush()
            if n % 10 == 0 or n == len(todo):
                el = time.time() - t_start; eta = el / n * (len(todo) - n)
                print(f"{time.strftime('%H:%M:%S')} {n}/{len(todo)} last={r['custom_id']} {lat/1000:.1f}s avg={el/n:.1f}s eta={eta/3600:.2f}h", flush=True)
    print(time.strftime('%Y-%m-%d %H:%M:%S'), "ALL DONE", flush=True)

if __name__ == "__main__":
    main()
