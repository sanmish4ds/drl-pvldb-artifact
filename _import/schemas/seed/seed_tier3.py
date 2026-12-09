#!/usr/bin/env python3
"""ESQ-Bench Tier-3 seeding: T3-A Core Banking + T3-B Insurance (Oracle).

Critical conditions:
  T3-A gl_accounts  500   - hierarchy depth >= 6, 5 root nodes
  T3-A customers   2000   - overlap across CUSTOMER / PARTY / CLIENT tables
  T3-A transactions 50000 - full 2-year date distribution
  T3-B policies    1000   - hierarchy depth >= 4 (Group->Master->Cert->Rider)
  T3-B claims      5000    - all claim statuses, 20% NULL reserve_amount
  T3-B reserves    8000    - NULL reserve amounts (NVL traps)
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from generate_schemas import build_core_banking, build_insurance  # noqa: E402
from seed_engine import seed_schema, report_empty, rand_date      # noqa: E402
from seed_tier2 import assign_domain, null_fraction               # noqa: E402

CLAIM_STATUS = ["OPEN", "CLOSED", "PENDING", "DENIED", "APPROVED",
                "IN_REVIEW", "SETTLED", "REOPENED"]


# --------------------------------------------------------------------------- #
# T3-A  CORE BANKING
# --------------------------------------------------------------------------- #
def _entity_names(rows, n):
    for i in range(min(n, len(rows))):
        rows[i]["name"] = f"ENTITY-{i + 1:05d}"


def fx_customers(rows, ids, rng):
    _entity_names(rows, 2000)


def fx_parties(rows, ids, rng):
    _entity_names(rows, 1500)      # overlap ENTITY-00001..01500 with customers


def fx_clients(rows, ids, rng):
    _entity_names(rows, 1200)      # overlap ENTITY-00001..01200 with both


def fx_gl_accounts(rows, ids, rng):
    # 5 parallel chains -> 5 roots, depth up to 100 (>= 6 guaranteed).
    for j, r in enumerate(rows):
        i = j + 1
        r["parent_account_id"] = (i - 5) if i > 5 else None
        r["account_level"] = ((i - 1) // 5) + 1


def fx_transactions(rows, ids, rng):
    for r in rows:
        r["txn_date"] = rand_date(rng)               # full 2-year distribution
        r["amount"] = round(rng.uniform(1, 5e6), 2)


def seed_t3a(db):
    s = build_core_banking()
    counts = {"transactions": 50000, "gl_accounts": 500,
              "customers": 2000, "parties": 1500, "clients": 1200}
    fixups = {"customers": fx_customers, "parties": fx_parties, "clients": fx_clients,
              "gl_accounts": fx_gl_accounts, "transactions": fx_transactions}
    print(f"=== T3-A CORE_BANKING [{db.engine}] ===")
    seed_schema(db, s, counts, fixups, default_n=20, rng_seed=301, verbose=False)
    print("  seeded transactions=50000 gl_accounts=500 customers=2000 parties=1500 "
          "clients=1200 (+172 supporting tables @20)")


# --------------------------------------------------------------------------- #
# T3-B  INSURANCE
# --------------------------------------------------------------------------- #
def fx_policies(rows, ids, rng):
    # 4-level hierarchy: GROUP(1..50) -> MASTER(51..200) -> CERT(201..500) -> RIDER(501..1000)
    for j, r in enumerate(rows):
        i = j + 1
        if i <= 50:
            r["policy_level"], r["parent_policy_id"] = "GROUP", None
        elif i <= 200:
            r["policy_level"], r["parent_policy_id"] = "MASTER", rng.randint(1, 50)
        elif i <= 500:
            r["policy_level"], r["parent_policy_id"] = "CERT", rng.randint(51, 200)
        else:
            r["policy_level"], r["parent_policy_id"] = "RIDER", rng.randint(201, 500)


def fx_claims(rows, ids, rng):
    assign_domain(rows, "status", CLAIM_STATUS, rng)
    for r in rows:
        r["claim_amount"] = round(rng.uniform(100, 2e6), 2)
        r["reserve_amount"] = round(rng.uniform(0, 1e6), 2)
    null_fraction(rows, "reserve_amount", 0.20, rng)     # 20% NULL reserve_amount


def fx_reserves(rows, ids, rng):
    for r in rows:
        r["reserve_amount"] = round(rng.uniform(0, 5e5), 2)
    null_fraction(rows, "reserve_amount", 0.25, rng)     # NVL traps


def seed_t3b(db):
    s = build_insurance()
    counts = {"policies": 1000, "claims": 5000, "reserves": 8000}
    fixups = {"policies": fx_policies, "claims": fx_claims, "reserves": fx_reserves}
    print(f"=== T3-B INSURANCE [{db.engine}] ===")
    seed_schema(db, s, counts, fixups, default_n=20, rng_seed=302, verbose=False)
    print("  seeded policies=1000 claims=5000 reserves=8000 (+165 supporting tables @20)")


if __name__ == "__main__":
    import sys
    from dbio import open_db
    engine = sys.argv[1] if len(sys.argv) > 1 else "oracle"
    for owner, builder, seed_fn in (("CORE_BANKING", build_core_banking, seed_t3a),
                                    ("INSURANCE", build_insurance, seed_t3b)):
        db = open_db(engine, owner)
        seed_fn(db)
        empties = report_empty(db, builder())
        print(f"{owner}: empty tables = {len(empties)}" + (f" -> {empties}" if empties else ""))
        db.close()
    print(f"Tier 3 seeding complete [{engine}].")
