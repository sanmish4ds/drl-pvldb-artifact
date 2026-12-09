#!/usr/bin/env python3
"""Declared foreign keys from the BEAVER MySQL dumps (DDL only; gold join_keys are never used).
Reads CREATE TABLE blocks streamed from data/beaver/beaver_db.zip -> data/beaver/fks.json {db: [[t1, t2], ...]}"""
import json, re, subprocess, sys
from pathlib import Path
D = Path(__file__).resolve().parents[1] / "data/beaver"
out = {}
for db in ("dw", "nova", "neutron"):
    p = subprocess.Popen(["unzip", "-p", str(D / "beaver_db.zip"), f"beaver_db/{db}.sql"], stdout=subprocess.PIPE, text=True, errors="replace")
    cur = None; edges = set()
    for line in p.stdout:
        if line.startswith("INSERT"): continue
        m = re.match(r"CREATE TABLE `([^`]+)`", line)
        if m: cur = m.group(1).lower(); continue
        m = re.search(r"REFERENCES `([^`]+)`", line)
        if m and cur and m.group(1).lower() != cur: edges.add(tuple(sorted((cur, m.group(1).lower()))))
    p.wait(); out[db] = sorted(map(list, edges)); print(db, len(edges), file=sys.stderr)
(D / "fks.json").write_text(json.dumps(out, indent=0))
