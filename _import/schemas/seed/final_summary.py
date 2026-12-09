#!/usr/bin/env python3
"""Consolidated ESQ-Bench zero-empty + row-count report for one engine.

Usage:  python final_summary.py [oracle|postgres|mysql|sqlserver]
"""
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from dbio import open_db, db_name  # noqa: E402

ENGINE = sys.argv[1] if len(sys.argv) > 1 else "oracle"
OWNERS = ["SALES_ORDER", "UNIVERSITY", "PORTFOLIO_MGMT", "HEALTHCARE",
          "CORE_BANKING", "INSURANCE"]
TIER = {"SALES_ORDER": "T1-A", "UNIVERSITY": "T1-B", "PORTFOLIO_MGMT": "T2-A",
        "HEALTHCARE": "T2-B", "CORE_BANKING": "T3-A", "INSURANCE": "T3-B"}


def list_tables(db, owner):
    cur = db.con.cursor()
    if ENGINE == "oracle":
        cur.execute("SELECT table_name FROM user_tables")
    elif ENGINE == "mysql":
        cur.execute("SELECT table_name FROM information_schema.tables "
                    "WHERE table_type='BASE TABLE' AND table_schema = %s",
                    (db_name(owner),))
    else:  # postgres / sqlserver
        cur.execute("SELECT table_name FROM information_schema.tables "
                    "WHERE table_type='BASE TABLE' AND table_schema = %s",
                    ("public" if ENGINE == "postgres" else "dbo",))
    return [r[0] for r in cur.fetchall()]


grand_tables = grand_rows = grand_empty = 0
print(f"ESQ-Bench data summary [{ENGINE}]")
print(f"{'Tier':<6}{'Schema':<18}{'Tables':>8}{'Rows':>12}{'Empty':>8}")
print("-" * 52)
for owner in OWNERS:
    db = open_db(ENGINE, owner)
    tabs = list_tables(db, owner)
    rows = empty = 0
    for t in tabs:
        n = db.count(t)
        rows += n
        empty += (n == 0)
    db.close()
    print(f"{TIER[owner]:<6}{owner:<18}{len(tabs):>8}{rows:>12,}{empty:>8}")
    grand_tables += len(tabs)
    grand_rows += rows
    grand_empty += empty
print("-" * 52)
print(f"{'TOTAL':<24}{grand_tables:>8}{grand_rows:>12,}{grand_empty:>8}")
print(f"\nZero-empty hard rule: {'SATISFIED' if grand_empty == 0 else 'VIOLATED'}")
