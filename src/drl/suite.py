"""Load the 1,000-question verification suite, catalogs, hints and DB connections."""
from __future__ import annotations

import json
import os
from pathlib import Path

from .catalog import load_ddl_file
from .routers import BM25Tables
from .runner import Question, SchemaInfo

ROOT = Path(__file__).resolve().parents[2]
IMPORT = ROOT / "_import" / "schemas"
DDL_FILES = {"SALES_ORDER": "01_t1a_sales_order.sql", "UNIVERSITY": "02_t1b_university.sql",
             "PORTFOLIO_MGMT": "03_t2a_portfolio_mgmt.sql", "HEALTHCARE": "04_t2b_healthcare.sql",
             "CORE_BANKING": "05_t3a_core_banking.sql", "INSURANCE": "06_t3b_insurance.sql"}


def load_questions(dialect: str = "postgres", path: Path | None = None) -> list[Question]:
    path = path or IMPORT / "questions" / ("verification_suite_1000_mysql.json" if dialect == "mysql"
                                           else "verification_suite_1000.json")
    d = json.loads(Path(path).read_text())
    key = {"postgres": "pg", "mysql": "mysql"}[dialect]
    out = []
    for q in d["questions"]:
        if q.get(f"{key}_skip"):
            continue
        out.append(Question(q["id"], q["schema"], q["question"], q.get(f"{key}_gold_sql") or q["gold_sql"],
                            q.get("category", "")))
    return out


def load_hints() -> dict[str, str]:
    h = {}
    for t in (1, 2, 3):
        p = IMPORT / "questions" / f"tier{t}_schema_hints.json"
        if p.exists():
            h.update(json.loads(p.read_text()))
    return h


def hot_tables_from_db(conn, dialect: str, min_rows: int = 5000) -> set[str]:
    cur = conn.cursor()
    if dialect == "postgres":
        cur.execute("SELECT relname, n_live_tup FROM pg_stat_user_tables")
    else:
        cur.execute("SELECT table_name, table_rows FROM information_schema.tables WHERE table_schema = DATABASE()")
    rows = cur.fetchall()
    conn.rollback()
    return {str(t).lower() for t, n in rows if (n or 0) >= min_rows}


def load_schemas(dialect: str = "postgres", connect=None, hot_min_rows: int = 5000) -> dict[str, SchemaInfo]:
    hints = load_hints()
    sub = "postgres" if dialect == "postgres" else "mysql"
    out = {}
    for owner, f in DDL_FILES.items():
        cat = load_ddl_file(IMPORT / sub / f, dialect)
        hot = set()
        if connect is not None:
            c = connect(owner)
            hot = hot_tables_from_db(c, dialect, hot_min_rows)
            c.close()
        ht = hints.get(owner)
        out[owner] = SchemaInfo(cat.tables, cat.graph, ht, {owner: ht} if ht else None, hot, BM25Tables(cat.tables))
    return out


def connector(dialect: str):
    if dialect == "postgres":
        import psycopg2

        def c(owner):
            return psycopg2.connect(host=os.environ.get("PGHOST", "127.0.0.1"), port=int(os.environ.get("PGPORT", 5432)),
                                    user=os.environ.get("PGUSER", "box"), password=os.environ.get("PGPASSWORD", ""),
                                    dbname=owner.lower())
    else:
        import pymysql

        def c(owner):
            return pymysql.connect(host=os.environ.get("MYSQL_HOST", "127.0.0.1"), port=int(os.environ.get("MYSQL_PORT", 3306)),
                                   user=os.environ.get("MYSQL_USER", "box"), password=os.environ.get("MYSQL_PWD_DRL", ""),
                                   database=owner.lower(), autocommit=False)
    return c
