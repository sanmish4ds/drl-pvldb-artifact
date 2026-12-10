#!/usr/bin/env python3
"""Light network-only OpenAI Batch API client (no inference locally, no DB work).
The key is read in-process from an env file and never printed, logged or written.
  python3 openai_batch_client.py models  <env> <model>                 # FREE: confirm the model id exists
  python3 openai_batch_client.py submit  <env> <requests.jsonl> <out_meta.json>
  python3 openai_batch_client.py status  <env> <batch_id> <out_meta.json>
  python3 openai_batch_client.py results <env> <batch_id> <out_raw.jsonl>   # raw, verbatim
requests.jsonl lines: {"custom_id","method":"POST","url":"/v1/chat/completions","body":{...}} (built on the box)."""
import json, sys, uuid, urllib.request, urllib.error

API = "https://api.openai.com/v1"
ALLOWED_MODEL = "gpt-5.4"


def key_from(envp):
    for line in open(envp):
        if line.strip().startswith("OPENAI_API_KEY="):
            return line.split("=", 1)[1].strip().strip('"').strip("'")
    sys.exit("OPENAI_API_KEY not found")


def call(key, method, path, body=None, raw_body=None, headers=None):
    h = {"Authorization": f"Bearer {key}"}
    h.update(headers or {})
    data = raw_body if raw_body is not None else (json.dumps(body).encode() if body is not None else None)
    if body is not None:
        h["Content-Type"] = "application/json"
    req = urllib.request.Request(API + path, method=method, data=data, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=600) as r:
            return r.read()
    except urllib.error.HTTPError as e:
        sys.exit(f"HTTP {e.code}: {e.read().decode()[:600]}")


def upload(key, path):
    b = uuid.uuid4().hex
    content = open(path, "rb").read()
    parts = (f"--{b}\r\nContent-Disposition: form-data; name=\"purpose\"\r\n\r\nbatch\r\n"
             f"--{b}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"requests.jsonl\"\r\n"
             f"Content-Type: application/jsonl\r\n\r\n").encode() + content + f"\r\n--{b}--\r\n".encode()
    return json.loads(call(key, "POST", "/files", raw_body=parts,
                           headers={"Content-Type": f"multipart/form-data; boundary={b}"}))["id"]


def summary(d):
    return {k: d.get(k) for k in ("id", "status", "request_counts", "created_at", "completed_at", "output_file_id",
                                  "error_file_id", "errors", "usage")}


def main():
    cmd, envp = sys.argv[1], sys.argv[2]
    key = key_from(envp)
    if cmd == "models":
        ids = {m["id"] for m in json.loads(call(key, "GET", "/models"))["data"]}
        print(json.dumps({"model": sys.argv[3], "available": sys.argv[3] in ids,
                          "gpt5_family": sorted(i for i in ids if i.startswith("gpt-5"))[:40]}))
    elif cmd == "submit":
        n = 0
        for l in open(sys.argv[3]):
            r = json.loads(l); n += 1
            if r["body"].get("model") != ALLOWED_MODEL or r["url"] != "/v1/chat/completions":
                sys.exit(f"refusing: {r['custom_id']} model/url")
        fid = upload(key, sys.argv[3])
        d = json.loads(call(key, "POST", "/batches", {"input_file_id": fid, "endpoint": "/v1/chat/completions",
                                                      "completion_window": "24h"}))
        json.dump(summary(d), open(sys.argv[4], "w"), indent=1)
        print(json.dumps(summary(d) | {"n_requests": n}))
    elif cmd == "status":
        d = json.loads(call(key, "GET", f"/batches/{sys.argv[3]}"))
        json.dump(summary(d), open(sys.argv[4], "w"), indent=1)
        print(json.dumps(summary(d)))
    elif cmd == "results":
        d = json.loads(call(key, "GET", f"/batches/{sys.argv[3]}"))
        if d.get("status") != "completed":
            sys.exit(f"not completed: {d.get('status')}")
        raw = call(key, "GET", f"/files/{d['output_file_id']}/content")
        open(sys.argv[4], "wb").write(raw)
        out = {"bytes": len(raw), "lines": raw.count(b"\n"), "request_counts": d.get("request_counts")}
        if d.get("error_file_id"):
            er = call(key, "GET", f"/files/{d['error_file_id']}/content")
            open(sys.argv[4] + ".errors", "wb").write(er); out["error_lines"] = er.count(b"\n")
        print(json.dumps(out))
    else:
        sys.exit("unknown command")


if __name__ == "__main__":
    main()
