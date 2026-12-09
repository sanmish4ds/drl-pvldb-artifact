#!/usr/bin/env python3
"""Verify ESQ-Bench Tier-3 critical conditions on Oracle."""
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from seed_engine import connect  # noqa: E402


def one(cur, sql):
    cur.execute(sql)
    return cur.fetchone()[0]


def check(label, got, want, cmp="eq"):
    ok = (got == want) if cmp == "eq" else (got >= want)
    sym = ">=" if cmp == "ge" else "="
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}: got={got} want{sym}{want}")


print("=== T3-A CORE_BANKING ===")
c = connect("CORE_BANKING").cursor()
check("gl_accounts count", one(c, "SELECT COUNT(*) FROM gl_accounts"), 500)
check("gl_accounts root nodes", one(c, "SELECT COUNT(*) FROM gl_accounts WHERE parent_account_id IS NULL"), 5)
check("gl_accounts hierarchy depth", one(c,
    "SELECT MAX(LEVEL) FROM gl_accounts START WITH parent_account_id IS NULL "
    "CONNECT BY PRIOR gl_account_id = parent_account_id"), 6, "ge")
check("customers count", one(c, "SELECT COUNT(*) FROM customers"), 2000)
check("CUSTOMER/PARTY/CLIENT overlap", one(c,
    "SELECT COUNT(*) FROM (SELECT name FROM customers INTERSECT SELECT name FROM parties "
    "INTERSECT SELECT name FROM clients)"), 1200)
check("transactions count", one(c, "SELECT COUNT(*) FROM transactions"), 50000)
yr_lo = one(c, "SELECT EXTRACT(YEAR FROM MIN(txn_date)) FROM transactions")
yr_hi = one(c, "SELECT EXTRACT(YEAR FROM MAX(txn_date)) FROM transactions")
check("transaction date span 2023-2024", (yr_lo, yr_hi), (2023, 2024))

print("=== T3-B INSURANCE ===")
c = connect("INSURANCE").cursor()
check("policies count", one(c, "SELECT COUNT(*) FROM policies"), 1000)
check("policy hierarchy depth (Group>Master>Cert>Rider)", one(c,
    "SELECT MAX(LEVEL) FROM policies START WITH parent_policy_id IS NULL "
    "CONNECT BY PRIOR policy_id = parent_policy_id"), 4, "ge")
check("policy levels present", one(c, "SELECT COUNT(DISTINCT policy_level) FROM policies"), 4)
check("claims count", one(c, "SELECT COUNT(*) FROM claims"), 5000)
check("claim statuses present", one(c, "SELECT COUNT(DISTINCT status) FROM claims"), 8)
check("claims NULL reserve_amount (20%)", one(c, "SELECT COUNT(*) FROM claims WHERE reserve_amount IS NULL"), 1000)
check("reserves count", one(c, "SELECT COUNT(*) FROM reserves"), 8000)
check("reserves NULL reserve_amount (NVL traps)", one(c, "SELECT COUNT(*) FROM reserves WHERE reserve_amount IS NULL"), 2000)
