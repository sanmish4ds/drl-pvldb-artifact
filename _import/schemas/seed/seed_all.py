#!/usr/bin/env python3
"""
Seed the entire ESQ-Bench (all 6 schemas, all tiers) on one engine.

Usage:  python seed_all.py [oracle|postgres|mysql|sqlserver]
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from dbio import open_db                                              # noqa: E402
from generate_schemas import (build_portfolio_management, build_healthcare,  # noqa: E402
                              build_core_banking, build_insurance)
from seed_tier1 import seed_sales_order, seed_university             # noqa: E402
from seed_tier2 import seed_t2a, seed_t2b                            # noqa: E402
from seed_tier3 import seed_t3a, seed_t3b                            # noqa: E402
from seed_engine import report_empty                                # noqa: E402

# (owner, seed function, builder-or-None for report_empty)
PLAN = [
    ("SALES_ORDER",    seed_sales_order, None),
    ("UNIVERSITY",     seed_university,  None),
    ("PORTFOLIO_MGMT", seed_t2a, build_portfolio_management),
    ("HEALTHCARE",     seed_t2b, build_healthcare),
    ("CORE_BANKING",   seed_t3a, build_core_banking),
    ("INSURANCE",      seed_t3b, build_insurance),
]


def main():
    engine = sys.argv[1] if len(sys.argv) > 1 else "oracle"
    print(f"################  ESQ-Bench seeding on {engine}  ################")
    total_empty = 0
    for owner, seed_fn, builder in PLAN:
        db = open_db(engine, owner)
        seed_fn(db)
        if builder is not None:
            empties = report_empty(db, builder())
            total_empty += len(empties)
            if empties:
                print(f"  WARNING {owner} empty: {empties}")
        db.close()
    print(f"################  done [{engine}]  empty(T2/T3)={total_empty}  ################")


if __name__ == "__main__":
    main()
