#!/usr/bin/env python3
"""Gate precision/recall against the manual audit (audit/plan_audit_sheet.csv filled in by the auditor)."""
import csv, json, math, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
def wilson(k, n, z=1.96):
    if not n: return (None, None)
    p = k / n; d = 1 + z * z / n; c = p + z * z / (2 * n); h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)); return ((c - h) / d, (c + h) / d)
lab = {r["item_id"]: r for r in csv.DictReader(open(ROOT / "audit/plan_audit_sheet.csv"))}
key = {r["item_id"]: r for r in csv.DictReader(open(ROOT / "audit/plan_audit_key.csv"))}
col = "AUDITOR_should_gate_block (Y/N)"
done = {i: lab[i][col].strip().upper()[:1] for i in lab if lab[i][col].strip()}
if len(done) < len(lab): sys.exit(f"{len(lab) - len(done)} items not labelled yet; the paper keeps the audit PENDING")
flag = {i: key[i]["gate_verdict_r5000"].startswith("FLAG") for i in lab}
tp = sum(flag[i] and done[i] == "Y" for i in lab); fp = sum(flag[i] and done[i] == "N" for i in lab)
fn = sum((not flag[i]) and done[i] == "Y" for i in lab); tn = sum((not flag[i]) and done[i] == "N" for i in lab)
res = {"n": len(lab), "tp": tp, "fp": fp, "fn": fn, "tn": tn, "precision": tp / max(1, tp + fp), "precision_wilson95": wilson(tp, tp + fp),
       "recall_on_sample": tp / max(1, tp + fn), "note": "stratified 50/50 sample: recall is on the sample, not the population"}
(ROOT / "audit/plan_audit_result.json").write_text(json.dumps(res, indent=1)); print(json.dumps(res, indent=1))
