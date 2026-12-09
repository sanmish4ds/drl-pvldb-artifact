#!/usr/bin/env python3
"""Verify ESQ-Bench critical conditions on MySQL (all tiers)."""
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from dbio import open_db  # noqa: E402

PASS = FAIL = 0


def chk(cur, label, sql, want, cmp="eq"):
    global PASS, FAIL
    cur.execute(sql)
    got = cur.fetchone()[0]
    ok = (got == want) if cmp == "eq" else (got >= want)
    PASS += ok
    FAIL += (not ok)
    sym = ">=" if cmp == "ge" else "="
    print(f"  [{'PASS' if ok else 'FAIL'}] {label}: got={got} want{sym}{want}")


def run(owner, fn):
    db = open_db("mysql", owner)
    try:
        fn(db.con.cursor())
    finally:
        db.close()


def t1a(c):
    chk(c, "customers", "SELECT COUNT(*) FROM customers", 1000)
    chk(c, "no-order customers", "SELECT COUNT(*) FROM customers c WHERE NOT EXISTS (SELECT 1 FROM orders o WHERE o.customer_id=c.customer_id)", 100)
    chk(c, "NULL email", "SELECT COUNT(*) FROM customers WHERE email IS NULL", 150)
    chk(c, "tied signup_date", "SELECT MAX(cnt) FROM (SELECT COUNT(*) cnt FROM customers GROUP BY signup_date) z", 50)
    chk(c, "products", "SELECT COUNT(*) FROM products", 200)
    chk(c, "categories represented", "SELECT COUNT(DISTINCT category_id) FROM products", 12)
    chk(c, "tied price pairs", "SELECT COUNT(*) FROM (SELECT unit_price FROM products GROUP BY unit_price HAVING COUNT(*)=2) z", 10)
    chk(c, "orders", "SELECT COUNT(*) FROM orders", 5000)
    chk(c, "NULL total_amount", "SELECT COUNT(*) FROM orders WHERE total_amount IS NULL", 250)
    chk(c, "order_lines", "SELECT COUNT(*) FROM order_lines", 15000)
    chk(c, "products never ordered", "SELECT COUNT(*) FROM products p WHERE NOT EXISTS (SELECT 1 FROM order_lines l WHERE l.product_id=p.product_id)", 20)


def t1b(c):
    chk(c, "students", "SELECT COUNT(*) FROM students", 500)
    chk(c, "NULL gpa", "SELECT COUNT(*) FROM students WHERE gpa IS NULL", 50)
    chk(c, "no-enroll students", "SELECT COUNT(*) FROM students s WHERE NOT EXISTS (SELECT 1 FROM enrollments e WHERE e.student_id=s.student_id)", 50)
    chk(c, "enrollments", "SELECT COUNT(*) FROM enrollments", 3000)
    chk(c, "distinct grades", "SELECT COUNT(DISTINCT grade) FROM enrollments", 7)
    chk(c, "NULL grades present", "SELECT CASE WHEN COUNT(*)>0 THEN 1 ELSE 0 END FROM enrollments WHERE grade IS NULL", 1)


def t2a(c):
    chk(c, "portfolios", "SELECT COUNT(*) FROM portfolios", 300)
    chk(c, "portfolio STATUS values", "SELECT COUNT(DISTINCT status) FROM portfolios", 5)
    chk(c, "NULL benchmark", "SELECT COUNT(*) FROM portfolios WHERE benchmark IS NULL", 50)
    chk(c, "positions", "SELECT COUNT(*) FROM positions", 10000)
    chk(c, "NULL market_value", "SELECT COUNT(*) FROM positions WHERE market_value IS NULL", 1500)
    chk(c, "asset classes", "SELECT COUNT(DISTINCT asset_class) FROM positions", 8)
    chk(c, "transactions", "SELECT COUNT(*) FROM transactions", 20000)
    chk(c, "transaction types", "SELECT COUNT(DISTINCT transaction_type) FROM transactions", 8)
    chk(c, "compliance_rules", "SELECT COUNT(*) FROM compliance_rules", 500)
    chk(c, "compliance STATUS values", "SELECT COUNT(DISTINCT status) FROM compliance_rules", 5)
    chk(c, "STATUS non-overlapping", "SELECT COUNT(*) FROM (SELECT status FROM portfolios INTERSECT SELECT status FROM compliance_rules) z", 0)
    chk(c, "txn min year", "SELECT EXTRACT(YEAR FROM MIN(trade_date)) FROM transactions", 2023)
    chk(c, "txn max year", "SELECT EXTRACT(YEAR FROM MAX(trade_date)) FROM transactions", 2024)


def t2b(c):
    chk(c, "patients", "SELECT COUNT(*) FROM patients", 1000)
    chk(c, "NULL insurance_id", "SELECT COUNT(*) FROM patients WHERE insurance_id IS NULL", 150)
    chk(c, "age buckets", "SELECT COUNT(DISTINCT LEAST(FLOOR(TIMESTAMPDIFF(YEAR, dob, '2026-01-01')/20),4)) FROM patients", 5)
    chk(c, "encounters", "SELECT COUNT(*) FROM encounters", 8000)
    chk(c, "encounter types", "SELECT COUNT(DISTINCT encounter_type) FROM encounters", 6)
    chk(c, "diagnoses", "SELECT COUNT(*) FROM diagnoses", 15000)
    chk(c, "NULL diagnosis_code", "SELECT COUNT(*) FROM diagnoses WHERE diagnosis_code IS NULL", 750)
    chk(c, "ICD categories", "SELECT COUNT(DISTINCT i.icd_category) FROM diagnoses d JOIN icd_codes i ON d.icd_code_id=i.icd_code_id", 19)


def t3a(c):
    chk(c, "gl_accounts", "SELECT COUNT(*) FROM gl_accounts", 500)
    chk(c, "gl root nodes", "SELECT COUNT(*) FROM gl_accounts WHERE parent_account_id IS NULL", 5)
    chk(c, "gl hierarchy depth", "WITH RECURSIVE h AS (SELECT gl_account_id, 1 lvl FROM gl_accounts WHERE parent_account_id IS NULL UNION ALL SELECT g.gl_account_id, h.lvl+1 FROM gl_accounts g JOIN h ON g.parent_account_id=h.gl_account_id) SELECT MAX(lvl) FROM h", 6, "ge")
    chk(c, "customers", "SELECT COUNT(*) FROM customers", 2000)
    chk(c, "CUSTOMER/PARTY/CLIENT overlap", "SELECT COUNT(*) FROM (SELECT name FROM customers INTERSECT SELECT name FROM parties INTERSECT SELECT name FROM clients) z", 1200)
    chk(c, "transactions", "SELECT COUNT(*) FROM transactions", 50000)
    chk(c, "txn min year", "SELECT EXTRACT(YEAR FROM MIN(txn_date)) FROM transactions", 2023)
    chk(c, "txn max year", "SELECT EXTRACT(YEAR FROM MAX(txn_date)) FROM transactions", 2024)


def t3b(c):
    chk(c, "policies", "SELECT COUNT(*) FROM policies", 1000)
    chk(c, "policy hierarchy depth", "WITH RECURSIVE h AS (SELECT policy_id, 1 lvl FROM policies WHERE parent_policy_id IS NULL UNION ALL SELECT p.policy_id, h.lvl+1 FROM policies p JOIN h ON p.parent_policy_id=h.policy_id) SELECT MAX(lvl) FROM h", 4, "ge")
    chk(c, "policy levels", "SELECT COUNT(DISTINCT policy_level) FROM policies", 4)
    chk(c, "claims", "SELECT COUNT(*) FROM claims", 5000)
    chk(c, "claim statuses", "SELECT COUNT(DISTINCT status) FROM claims", 8)
    chk(c, "claims NULL reserve_amount", "SELECT COUNT(*) FROM claims WHERE reserve_amount IS NULL", 1000)
    chk(c, "reserves", "SELECT COUNT(*) FROM reserves", 8000)
    chk(c, "reserves NULL reserve_amount", "SELECT COUNT(*) FROM reserves WHERE reserve_amount IS NULL", 2000)


for label, owner, fn in (
    ("T1-A SALES_ORDER", "SALES_ORDER", t1a),
    ("T1-B UNIVERSITY", "UNIVERSITY", t1b),
    ("T2-A PORTFOLIO_MGMT", "PORTFOLIO_MGMT", t2a),
    ("T2-B HEALTHCARE", "HEALTHCARE", t2b),
    ("T3-A CORE_BANKING", "CORE_BANKING", t3a),
    ("T3-B INSURANCE", "INSURANCE", t3b),
):
    print(f"=== {label} ===")
    run(owner, fn)

print(f"\nMySQL verification: {PASS} PASS / {FAIL} FAIL")
