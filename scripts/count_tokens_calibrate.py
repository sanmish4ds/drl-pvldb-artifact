#!/usr/bin/env python3
"""Local token-count calibration. Uses tiktoken o200k_base; no hosted tokenizer API.
Usage: python3 count_tokens_calibrate.py <sample.jsonl> <out.json>
Each sample line: {"stratum", "custom_id", "o200k_input", "params": {"system", "messages"}}.
Writes the same per-line records with local_input filled from the local estimator.
A hosted count_tokens endpoint is not called."""
import json
import sys

import tiktoken

ENC = tiktoken.get_encoding("o200k_base")


def count_params(params: dict) -> int:
    n = len(ENC.encode(params.get("system") or ""))
    for m in params.get("messages") or []:
        n += len(ENC.encode(m.get("content") or ""))
    return n


def main(argv: list[str] | None = None) -> None:
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) == 3:
        # Old CLI was <sample> <env> <out>; the env file held a hosted API key and is ignored.
        sample, _envp, outp = args
    elif len(args) == 2:
        sample, outp = args
    else:
        sys.exit("usage: count_tokens_calibrate.py <sample.jsonl> [<unused-env>] <out.json>")
    res = []
    for line in open(sample):
        d = json.loads(line)
        n = count_params(d.get("params") or {})
        res.append({
            "stratum": d["stratum"],
            "custom_id": d["custom_id"],
            "o200k_input": d.get("o200k_input", n),
            "local_input": n,
        })
    json.dump(res, open(outp, "w"), indent=1)
    print(json.dumps({"n": len(res), "ok": len(res), "estimator": "tiktoken-o200k_base"}))


if __name__ == "__main__":
    main()
