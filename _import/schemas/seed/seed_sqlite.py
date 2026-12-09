#!/usr/bin/env python3
"""
seed_sqlite.py — Apply DDL and seed all 6 ESQ-Bench schemas into SQLite .sqlite files.

Creates one .sqlite file per schema under data/sqlite/:
  sales_order.sqlite, university.sqlite, portfolio_mgmt.sqlite,
  healthcare.sqlite, core_banking.sqlite, insurance.sqlite

Usage:
  python schemas/seed/seed_sqlite.py
  python schemas/seed/seed_sqlite.py --schema SALES_ORDER   # single schema
"""
from __future__ import annotations

import argparse
import os
import sqlite3
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
SQLITE_DDL_DIR = PROJECT_ROOT / "schemas" / "sqlite"
SQLITE_DATA_DIR = PROJECT_ROOT / "data" / "sqlite"
SQLITE_DATA_DIR.mkdir(parents=True, exist_ok=True)

sys.path.insert(0, str(Path(__file__).parent))

# Schema → DDL file mapping
SCHEMA_DDL = {
    "SALES_ORDER":    "01_t1a_sales_order.sql",
    "UNIVERSITY":     "02_t1b_university.sql",
    "PORTFOLIO_MGMT": "03_t2a_portfolio_mgmt.sql",
    "HEALTHCARE":     "04_t2b_healthcare.sql",
    "CORE_BANKING":   "05_t3a_core_banking.sql",
    "INSURANCE":      "06_t3b_insurance.sql",
}


def apply_ddl(owner: str) -> sqlite3.Connection:
    """Drop existing .sqlite file, create fresh DB, apply DDL via executescript()."""
    db_path = SQLITE_DATA_DIR / f"{owner.lower()}.sqlite"
    if db_path.exists():
        db_path.unlink()

    ddl_file = SQLITE_DDL_DIR / SCHEMA_DDL[owner]
    ddl = ddl_file.read_text(encoding="utf-8")

    con = sqlite3.connect(str(db_path))
    # executescript() commits any pending transaction then runs the full script
    con.executescript(ddl)
    con.execute("PRAGMA journal_mode = WAL")
    con.commit()
    return con


def seed_schema(owner: str):
    """Apply DDL then seed rows by calling the tier-specific seeder via dbio."""
    from dbio import open_db  # noqa: E402

    print(f"=== {owner} [sqlite] ===")
    # Apply DDL first (creates fresh .sqlite)
    con = apply_ddl(owner)
    con.close()

    # Re-open via dbio and run the appropriate tier seeder
    db = open_db("sqlite", owner)
    try:
        if owner == "SALES_ORDER":
            from seed_tier1 import seed_sales_order  # noqa: E402
            seed_sales_order(db)
        elif owner == "UNIVERSITY":
            from seed_tier1 import seed_university  # noqa: E402
            seed_university(db)
        elif owner == "PORTFOLIO_MGMT":
            from seed_tier2 import seed_t2a  # noqa: E402
            seed_t2a(db)
        elif owner == "HEALTHCARE":
            from seed_tier2 import seed_t2b  # noqa: E402
            seed_t2b(db)
        elif owner == "CORE_BANKING":
            from seed_tier3 import seed_t3a  # noqa: E402
            seed_t3a(db)
        elif owner == "INSURANCE":
            from seed_tier3 import seed_t3b  # noqa: E402
            seed_t3b(db)
        db.commit()
    finally:
        db.close()


def verify_schema(owner: str) -> tuple[int, int]:
    """Return (tables_with_rows, empty_tables)."""
    db_path = SQLITE_DATA_DIR / f"{owner.lower()}.sqlite"
    con = sqlite3.connect(str(db_path))
    cur = con.cursor()
    cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")
    tables = [r[0] for r in cur.fetchall()]
    has_rows = empty = 0
    for t in tables:
        cur.execute(f'SELECT COUNT(*) FROM "{t}"')
        n = cur.fetchone()[0]
        if n > 0:
            has_rows += 1
        else:
            empty += 1
    con.close()
    return has_rows, empty


def main():
    ap = argparse.ArgumentParser(description="Seed ESQ-Bench schemas into SQLite")
    ap.add_argument("--schema", help="Single schema to seed (e.g. SALES_ORDER)")
    args = ap.parse_args()

    schemas = [args.schema.upper()] if args.schema else list(SCHEMA_DDL.keys())
    print(f"################  ESQ-Bench seeding on sqlite  ################")

    for owner in schemas:
        if owner not in SCHEMA_DDL:
            print(f"Unknown schema: {owner}. Valid: {list(SCHEMA_DDL)}")
            continue
        seed_schema(owner)
        has_rows, empty = verify_schema(owner)
        db_path = SQLITE_DATA_DIR / f"{owner.lower()}.sqlite"
        size_mb = db_path.stat().st_size / 1024 / 1024
        print(f"  {owner}: {has_rows} tables with rows, {empty} empty  ({size_mb:.1f} MB)")

    print(f"################  done [sqlite]  ################")


if __name__ == "__main__":
    main()
