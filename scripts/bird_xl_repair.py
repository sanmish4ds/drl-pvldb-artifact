#!/usr/bin/env python3
"""Check + one repair turn on BIRD-XL (paper Section 3.4, Table 10 'checked' columns).

NOT YET RUN IN THIS ARTIFACT. The paper says the check runs the draft on the
read-only SQLite database (bad names, columns, syntax) and a failed draft gets
one repair turn whose answer is final. The suite PostgreSQL function allowlist
is not applied.

This script reads already-scored first-attempt records. For unparseable or
exec_error rows it writes repair requests. It does not invent repaired SQL
or EX numbers.

  python3 scripts/bird_xl_repair.py build --records results/bird_xl/scored_q14/records.jsonl \\
      --manifest results/bird_xl/manifest_q14.json --tag q14
  # run the repair requests, then:
  python3 scripts/bird_xl_repair.py score --records <first.jsonl> --repairs <repair_raw.jsonl> \\
      --manifest results/bird_xl/manifest_q14.json --out results/bird_xl/scored_q14_checked
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))
import bird_xl as BX  # noqa: E402
from drl.admission import extract_sql  # noqa: E402
from drl.backends import AnthropicBatchBackend  # noqa: E402
from drl.prompts import repair_turn  # noqa: E402
from merged_catalog import bird_questions  # noqa: E402

FAIL = {"unparseable", "exec_error"}


def build(records, manifest, tag, out_path):
    man = json.loads(Path(manifest).read_text())
    items = man["items"] if "items" in man else man
    qs = {q["i"]: q for q in bird_questions()}
    reqs = []
    for line in open(records):
        r = json.loads(line)
        if r.get("outcome") not in FAIL:
            continue
        cid = r["custom_id"]
        meta = items[cid]
        q = qs[meta["i"]]
        reason = r.get("error") or r.get("outcome")
        prompt_user = repair_turn(str(reason))
        # reuse the original system prompt if the request file is present; otherwise rebuild later
        reqs.append({
            "custom_id": cid + "__r1",
            "first_custom_id": cid,
            "params": {
                "system": "Repair the previous SQLite SELECT. Return exactly one statement.",
                "messages": [
                    {"role": "user", "content": q["question"]},
                    {"role": "assistant", "content": r.get("pred_sql") or ""},
                    {"role": "user", "content": prompt_user},
                ],
                "max_tokens": 1024,
            },
        })
    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, "w") as f:
        for row in reqs:
            f.write(json.dumps(row) + "\n")
    print(len(reqs), "repair requests from", records, ". NOT YET RUN.")


def score(records, repairs, manifest, outdir):
    man = json.loads(Path(manifest).read_text())
    items = man["items"] if "items" in man else man
    qs = {q["i"]: q for q in bird_questions()}
    be = AnthropicBatchBackend()
    repair_sql = {}
    for line in open(repairs):
        if not line.strip():
            continue
        d = json.loads(line)
        g = be.parse_result(d)
        sql = extract_sql(g.raw_text, "sqlite", check_functions=False) if g.raw_text else None
        repair_sql[d["custom_id"]] = sql
    recs = []
    gold_cache = {}
    for line in open(records):
        r = json.loads(line)
        cid = r["custom_id"]
        if r.get("outcome") in FAIL and (cid + "__r1") in repair_sql:
            sql = repair_sql[cid + "__r1"]
            q = qs[r["i"]]
            if q["i"] not in gold_cache:
                gold_cache[q["i"]] = BX.gold_run(q["db"], q["sql"])[0]
            r = dict(r, repaired=True, pred_sql=sql)
            if sql is None:
                r["outcome"] = "unparseable"
            else:
                rows, err = BX.pred_run(q["db"], sql)
                r["error"] = err
                r["outcome"] = "exec_error" if rows is None else (
                    "delivered_correct" if set(rows) == set(gold_cache[q["i"]]) else "delivered_incorrect"
                )
        recs.append(r)
    out = ROOT / outdir
    out.mkdir(parents=True, exist_ok=True)
    (out / "records.jsonl").write_text("".join(json.dumps(r, default=str) + "\n" for r in recs))
    print("wrote", out / "records.jsonl", "n=", len(recs))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd")
    ap.add_argument("--records", required=True)
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--tag", default="q14")
    ap.add_argument("--repairs", default=None)
    ap.add_argument("--out", default=None)
    a = ap.parse_args()
    if a.cmd == "build":
        build(a.records, a.manifest, a.tag, a.out or f"results/bird_xl/requests_{a.tag}_repair.jsonl")
    elif a.cmd == "score":
        if not a.repairs:
            raise SystemExit("--repairs is required for score")
        score(a.records, a.repairs, a.manifest, a.out or "results/bird_xl/scored_checked")
    else:
        raise SystemExit("cmd must be build or score")
