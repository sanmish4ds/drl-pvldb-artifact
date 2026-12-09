#!/usr/bin/env python3
"""ESQ-Bench Tier-2 seeding: T2-A Portfolio Mgmt + T2-B Healthcare (Oracle)."""
import datetime as dt
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from generate_schemas import build_portfolio_management, build_healthcare  # noqa: E402
from seed_engine import seed_schema, report_empty, rand_date  # noqa: E402

# --- value domains (deliberately chosen so portfolio/compliance STATUS are disjoint) ---
PORT_STATUS = ["OPEN", "CLOSED", "SUSPENDED", "PENDING", "FROZEN"]
COMP_STATUS = ["ENABLED", "DISABLED", "DRAFT", "RETIRED", "UNDER_REVIEW"]
ASSET_CLASSES = ["EQUITY", "FIXED_INCOME", "CASH", "DERIVATIVE",
                 "REAL_ESTATE", "COMMODITY", "ALTERNATIVE", "FX"]
TXN_TYPES = ["BUY", "SELL", "DIVIDEND", "INTEREST", "FEE",
             "TRANSFER_IN", "TRANSFER_OUT", "SPLIT"]
ENC_TYPES = ["INPATIENT", "OUTPATIENT", "EMERGENCY", "URGENT_CARE",
             "TELEHEALTH", "WELLNESS"]
ICD_CATEGORIES = ["A00-B99", "C00-D49", "D50-D89", "E00-E89", "F01-F99",
                  "G00-G99", "H00-H59", "I00-I99", "J00-J99", "K00-K95",
                  "L00-L99", "M00-M99", "N00-N99", "O00-O9A", "P00-P96",
                  "Q00-Q99", "R00-R99", "S00-T88", "Z00-Z99"]


def assign_domain(rows, col, domain, rng):
    """Guarantee every value in `domain` appears at least once, rest random."""
    for idx, val in enumerate(domain):
        rows[idx][col] = val
    for r in rows[len(domain):]:
        r[col] = rng.choice(domain)


def null_fraction(rows, col, frac, rng):
    k = int(round(len(rows) * frac))
    for j in set(rng.sample(range(len(rows)), k)):
        rows[j][col] = None
    return k


# --------------------------------------------------------------------------- #
# T2-A  PORTFOLIO MANAGEMENT
# --------------------------------------------------------------------------- #
def fx_portfolios(rows, ids, rng):
    assign_domain(rows, "status", PORT_STATUS, rng)
    for r in rows:
        r["market_value"] = round(rng.uniform(1e5, 5e8), 2)
        r["benchmark"] = f"BMK-{rng.randint(1, 30):03d}"
        r["inception_date"] = rand_date(rng, dt.date(2015, 1, 1), dt.date(2024, 6, 30))
    null_fraction(rows, "benchmark", 50 / len(rows), rng)   # exactly 50 NULL benchmark


def fx_positions(rows, ids, rng):
    assign_domain(rows, "asset_class", ASSET_CLASSES, rng)
    for r in rows:
        r["market_value"] = round(rng.uniform(1e3, 1e7), 2)
        r["quantity"] = round(rng.uniform(1, 100000), 4)
    null_fraction(rows, "market_value", 0.15, rng)          # 15% NULL market_value


def fx_transactions(rows, ids, rng):
    assign_domain(rows, "transaction_type", TXN_TYPES, rng)
    for r in rows:
        r["trade_date"] = rand_date(rng)                    # full 2yr distribution
        r["amount"] = round(rng.uniform(100, 5e6), 2)
        r["quantity"] = round(rng.uniform(1, 50000), 4)


def fx_compliance_rules(rows, ids, rng):
    assign_domain(rows, "status", COMP_STATUS, rng)         # disjoint from PORT_STATUS
    rule_types = ["CONCENTRATION", "EXPOSURE", "RESTRICTED_LIST", "LIQUIDITY", "RATING"]
    for r in rows:
        r["rule_type"] = rng.choice(rule_types)
        r["threshold"] = round(rng.uniform(0.01, 0.95), 4)


def seed_t2a(db):
    s = build_portfolio_management()
    counts = {"portfolios": 300, "positions": 10000,
              "transactions": 20000, "compliance_rules": 500}
    fixups = {"portfolios": fx_portfolios, "positions": fx_positions,
              "transactions": fx_transactions, "compliance_rules": fx_compliance_rules}
    print(f"=== T2-A PORTFOLIO_MGMT [{db.engine}] ===")
    seed_schema(db, s, counts, fixups, default_n=40, rng_seed=201, verbose=False)
    print("  seeded portfolios=300 positions=10000 transactions=20000 compliance_rules=500 "
          "(+44 supporting tables @40)")


# --------------------------------------------------------------------------- #
# T2-B  HEALTHCARE
# --------------------------------------------------------------------------- #
def fx_patients(rows, ids, rng):
    # dob spanning all age ranges (relative to ~2026)
    buckets = [(2008, 2025), (1990, 2007), (1975, 1989), (1960, 1974), (1930, 1959)]
    for i, r in enumerate(rows):
        lo, hi = buckets[i % len(buckets)]
        r["dob"] = dt.date(rng.randint(lo, hi), rng.randint(1, 12), rng.randint(1, 28))
        r["insurance_id"] = f"INS-{rng.randint(1, 999999):06d}"
    null_fraction(rows, "insurance_id", 0.15, rng)          # 15% NULL insurance_id


def fx_encounters(rows, ids, rng):
    assign_domain(rows, "encounter_type", ENC_TYPES, rng)
    for r in rows:
        r["encounter_date"] = rand_date(rng)                # full distribution


def fx_icd_codes(rows, ids, rng):
    assign_domain(rows, "icd_category", ICD_CATEGORIES, rng)  # all chapters present
    for i, r in enumerate(rows):
        r["name"] = f"ICD code {i + 1}"


def fx_diagnoses(rows, ids, rng):
    icd_ids = ids.get("icd_codes") or [1]
    # guarantee every icd code (hence every category) is referenced
    for i, r in enumerate(rows):
        if i < len(icd_ids):
            r["icd_code_id"] = icd_ids[i]
        r["diagnosis_code"] = f"{rng.choice('ABCEFGHIJKMNRSTZ')}{rng.randint(0,99):02d}.{rng.randint(0,9)}"
    null_fraction(rows, "diagnosis_code", 0.05, rng)        # 5% NULL diagnosis_code


def seed_t2b(db):
    s = build_healthcare()
    counts = {"patients": 1000, "encounters": 8000, "icd_codes": 200, "diagnoses": 15000}
    fixups = {"patients": fx_patients, "encounters": fx_encounters,
              "icd_codes": fx_icd_codes, "diagnoses": fx_diagnoses}
    print(f"=== T2-B HEALTHCARE [{db.engine}] ===")
    seed_schema(db, s, counts, fixups, default_n=40, rng_seed=202, verbose=False)
    print("  seeded patients=1000 encounters=8000 icd_codes=200 diagnoses=15000 "
          "(+48 supporting tables @40)")


if __name__ == "__main__":
    import sys
    from dbio import open_db
    engine = sys.argv[1] if len(sys.argv) > 1 else "oracle"
    for owner, builder, seed_fn in (("PORTFOLIO_MGMT", build_portfolio_management, seed_t2a),
                                    ("HEALTHCARE", build_healthcare, seed_t2b)):
        db = open_db(engine, owner)
        seed_fn(db)
        empties = report_empty(db, builder())
        print(f"{owner}: empty tables = {len(empties)}" + (f" -> {empties}" if empties else ""))
        db.close()
    print(f"Tier 2 seeding complete [{engine}].")
