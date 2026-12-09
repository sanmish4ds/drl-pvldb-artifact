#!/usr/bin/env python3
"""Verify ESQ-Bench Tier-2 critical conditions on Oracle."""
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from seed_engine import connect  # noqa: E402


def one(cur, sql):
    cur.execute(sql)
    return cur.fetchone()[0]


def check(label, got, want):
    print(f"  [{'PASS' if got == want else 'FAIL'}] {label}: got={got} want={want}")


print("=== T2-A PORTFOLIO_MGMT ===")
c = connect("PORTFOLIO_MGMT").cursor()
check("portfolios count", one(c, "SELECT COUNT(*) FROM portfolios"), 300)
check("portfolio STATUS values present", one(c, "SELECT COUNT(DISTINCT status) FROM portfolios"), 5)
check("portfolios NULL benchmark", one(c, "SELECT COUNT(*) FROM portfolios WHERE benchmark IS NULL"), 50)
check("positions count", one(c, "SELECT COUNT(*) FROM positions"), 10000)
check("positions NULL market_value (15%)", one(c, "SELECT COUNT(*) FROM positions WHERE market_value IS NULL"), 1500)
check("positions asset classes present", one(c, "SELECT COUNT(DISTINCT asset_class) FROM positions"), 8)
check("transactions count", one(c, "SELECT COUNT(*) FROM transactions"), 20000)
check("transaction types present", one(c, "SELECT COUNT(DISTINCT transaction_type) FROM transactions"), 8)
check("compliance_rules count", one(c, "SELECT COUNT(*) FROM compliance_rules"), 500)
check("compliance STATUS values present", one(c, "SELECT COUNT(DISTINCT status) FROM compliance_rules"), 5)
check("STATUS domains NON-OVERLAPPING (portfolio vs compliance)", one(c,
    "SELECT COUNT(*) FROM (SELECT status FROM portfolios INTERSECT SELECT status FROM compliance_rules)"), 0)
yr_lo = one(c, "SELECT EXTRACT(YEAR FROM MIN(trade_date)) FROM transactions")
yr_hi = one(c, "SELECT EXTRACT(YEAR FROM MAX(trade_date)) FROM transactions")
check("transaction date span 2023-2024", (yr_lo, yr_hi), (2023, 2024))

print("=== T2-B HEALTHCARE ===")
c = connect("HEALTHCARE").cursor()
check("patients count", one(c, "SELECT COUNT(*) FROM patients"), 1000)
check("patients NULL insurance_id (15%)", one(c, "SELECT COUNT(*) FROM patients WHERE insurance_id IS NULL"), 150)
check("patient age buckets present (>=5)", one(c,
    "SELECT COUNT(DISTINCT WIDTH_BUCKET(FLOOR(MONTHS_BETWEEN(DATE '2026-01-01', dob)/12), 0, 100, 5)) "
    "FROM patients"), 5)
check("encounters count", one(c, "SELECT COUNT(*) FROM encounters"), 8000)
check("encounter types present", one(c, "SELECT COUNT(DISTINCT encounter_type) FROM encounters"), 6)
check("diagnoses count", one(c, "SELECT COUNT(*) FROM diagnoses"), 15000)
check("diagnoses NULL diagnosis_code (5%)", one(c, "SELECT COUNT(*) FROM diagnoses WHERE diagnosis_code IS NULL"), 750)
check("ICD categories represented in diagnoses", one(c,
    "SELECT COUNT(DISTINCT i.icd_category) FROM diagnoses d JOIN icd_codes i ON d.icd_code_id = i.icd_code_id"), 19)
