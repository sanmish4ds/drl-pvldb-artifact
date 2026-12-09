#!/usr/bin/env python3
"""
ESQ-Bench generic seeding engine (Oracle).

Introspects the table/column/FK structure straight from generate_schemas.py
(via table_columns) and seeds every table with deterministic, referentially
consistent rows.  Per-table 'fixups' inject the spec's critical conditions
(NULL ratios, value domains, date distributions, hierarchies).

Design goals:
  * deterministic   - seeded RNG, reproducible loads
  * referential     - FK columns always point at a real parent row
  * fast            - executemany + setinputsizes for typed bulk insert
  * zero-empty      - every table gets >= default_n rows unless overridden
"""
import datetime as dt
import os
import random
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from generate_schemas import table_columns, singular  # noqa: E402

DATE_LO, DATE_HI = dt.date(2023, 1, 1), dt.date(2024, 12, 31)
_NUM_RE = re.compile(r"NUMBER\((\d+)(?:,(\d+))?\)", re.I)
_VC_RE = re.compile(r"VARCHAR2?\((\d+)\)", re.I)


def connect(user):
    """Convenience Oracle connection (used by verify scripts)."""
    from dbio import OracleDB
    return OracleDB(user).con


def rand_date(rng, lo=DATE_LO, hi=DATE_HI):
    return lo + dt.timedelta(days=rng.randint(0, (hi - lo).days))


def _gen_value(c, name, i, rng):
    role = c["role"]
    if role == "name":
        return f"{singular(name)} {i}"[:200]
    if role == "status":
        return "ACTIVE"
    t = c.get("type", "").upper()
    if "TIMESTAMP" in t:
        return dt.datetime.combine(rand_date(rng), dt.time(rng.randint(0, 23), rng.randint(0, 59)))
    if "DATE" in t:
        return rand_date(rng)
    if "CLOB" in t:
        return f"{singular(name)} note {i}."
    m = _NUM_RE.search(t)
    if m:
        p = int(m.group(1))
        s = int(m.group(2)) if m.group(2) else 0
        maxint = 10 ** max(1, (p - s)) - 1
        maxint = min(maxint, 10 ** 9)
        return round(rng.uniform(0, maxint), s) if s else rng.randint(0, maxint)
    mv = _VC_RE.search(t)
    size = int(mv.group(1)) if mv else 200
    return f"{c['col'][:6]}-{i}"[:size]


def seed_schema(db, schema, counts=None, fixups=None, default_n=30, rng_seed=100,
                verbose=True):
    """Seed one schema through a backend-agnostic db object (see dbio.py)."""
    counts = counts or {}
    fixups = fixups or {}
    rng = random.Random(rng_seed)

    db.wipe([name for name, _, _ in reversed(schema.tables)])

    ids = {}
    for name, fks, extra in schema.tables:
        cols = table_columns(name, fks, extra)
        n = counts.get(name, default_n)
        insert_cols = [c for c in cols if c["role"] not in ("created_at", "updated_at")]
        colnames = [c["col"] for c in insert_cols]
        rows = []
        for i in range(1, n + 1):
            row = {}
            for c in cols:
                role = c["role"]
                if role in ("created_at", "updated_at"):
                    continue
                if role == "pk":
                    row[c["col"]] = i
                elif role == "fk":
                    parent = c["parent"]
                    if parent == name:                       # self reference
                        row[c["col"]] = rng.randint(1, i - 1) if i > 1 and rng.random() < 0.7 else None
                    else:
                        pids = ids.get(parent)
                        row[c["col"]] = rng.choice(pids) if pids else None
                else:
                    row[c["col"]] = _gen_value(c, name, i, rng)
            rows.append(row)

        fx = fixups.get(name)
        if fx:
            fx(rows, ids, rng)

        db.insert(name, colnames, [tuple(r[cn] for cn in colnames) for r in rows])
        ids[name] = list(range(1, n + 1))
        db.commit()
        if verbose:
            print(f"  {db.engine}:{name:<28} {n:>6} rows")

    return ids


def report_empty(db, schema):
    empties = [name for name, _, _ in schema.tables if db.count(name) == 0]
    return empties
