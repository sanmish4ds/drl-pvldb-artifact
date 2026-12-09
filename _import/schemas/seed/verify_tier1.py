#!/usr/bin/env python3
"""Verify ESQ-Bench Tier-1 critical conditions on Oracle."""
import os

import oracledb

WALLET = "/Users/sanjaymishra/Downloads/Wallet_prishivdb_new"
DSN = os.environ.get("DB_DSN", "")
PWD = os.environ.get("SCHEMA_PWD", "")
WPWD = os.environ.get("ORACLE_WALLET_PWD", "")


def connect(user):
    return oracledb.connect(user=user, password=PWD, dsn=DSN, config_dir=WALLET,
                            wallet_location=WALLET, wallet_password=WPWD)


def one(cur, sql):
    cur.execute(sql)
    return cur.fetchone()[0]


def check(label, got, want):
    ok = "PASS" if got == want else "FAIL"
    print(f"  [{ok}] {label}: got={got} want={want}")


print("=== T1-A SALES_ORDER ===")
c = connect("SALES_ORDER").cursor()
check("customers count", one(c, "SELECT COUNT(*) FROM customers"), 1000)
check("customers with no orders", one(c,
    "SELECT COUNT(*) FROM customers c WHERE NOT EXISTS "
    "(SELECT 1 FROM orders o WHERE o.customer_id=c.customer_id)"), 100)
check("NULL email (15%)", one(c, "SELECT COUNT(*) FROM customers WHERE email IS NULL"), 150)
check("max tied signup_date group", one(c,
    "SELECT MAX(cnt) FROM (SELECT COUNT(*) cnt FROM customers GROUP BY signup_date)"), 50)
check("products count", one(c, "SELECT COUNT(*) FROM products"), 200)
check("categories represented", one(c, "SELECT COUNT(DISTINCT category_id) FROM products"), 12)
check("tied price pairs (prices used by exactly 2)", one(c,
    "SELECT COUNT(*) FROM (SELECT unit_price FROM products GROUP BY unit_price HAVING COUNT(*)=2)"), 10)
check("orders count", one(c, "SELECT COUNT(*) FROM orders"), 5000)
check("NULL total_amount (5%)", one(c, "SELECT COUNT(*) FROM orders WHERE total_amount IS NULL"), 250)
check("order_lines count", one(c, "SELECT COUNT(*) FROM order_lines"), 15000)
check("products never ordered", one(c,
    "SELECT COUNT(*) FROM products p WHERE NOT EXISTS "
    "(SELECT 1 FROM order_lines l WHERE l.product_id=p.product_id)"), 20)
empty = one(c, "SELECT COUNT(*) FROM user_tables t WHERE NOT EXISTS "
    "(SELECT 1 FROM all_tab_statistics s WHERE 1=0)")  # placeholder, real check below
# zero-empty check across all tables
c.execute("SELECT table_name FROM user_tables")
tabs = [r[0] for r in c.fetchall()]
empties = [t for t in tabs if one(c, f"SELECT COUNT(*) FROM {t}") == 0]
check("zero empty tables (T1-A)", len(empties), 0)
if empties:
    print("    empty:", empties)

print("=== T1-B UNIVERSITY ===")
c = connect("UNIVERSITY").cursor()
check("students count", one(c, "SELECT COUNT(*) FROM students"), 500)
check("NULL gpa (10%)", one(c, "SELECT COUNT(*) FROM students WHERE gpa IS NULL"), 50)
check("students with no enrollments", one(c,
    "SELECT COUNT(*) FROM students s WHERE NOT EXISTS "
    "(SELECT 1 FROM enrollments e WHERE e.student_id=s.student_id)"), 50)
check("enrollments count", one(c, "SELECT COUNT(*) FROM enrollments"), 3000)
check("distinct non-null grades", one(c,
    "SELECT COUNT(DISTINCT grade) FROM enrollments"), 7)
check("NULL grades present", one(c,
    "SELECT CASE WHEN COUNT(*)>0 THEN 1 ELSE 0 END FROM enrollments WHERE grade IS NULL"), 1)
c.execute("SELECT table_name FROM user_tables")
tabs = [r[0] for r in c.fetchall()]
empties = [t for t in tabs if one(c, f"SELECT COUNT(*) FROM {t}") == 0]
check("zero empty tables (T1-B)", len(empties), 0)
if empties:
    print("    empty:", empties)
