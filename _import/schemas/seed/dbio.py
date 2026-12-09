#!/usr/bin/env python3
"""
Backend-agnostic DB I/O for the ESQ-Bench seeders.

Each DB object is bound to ONE schema (an Oracle user, or a Postgres/MySQL/
SQL Server database) and exposes a uniform interface so the same row-builders
and fixups drive every engine:

    db.wipe(tables_child_to_parent)
    db.insert(table, colnames, rows)     # rows = list of column-ordered tuples
    db.count(table)
    db.commit() / db.close()

Row values are plain Python objects (int, float, str, datetime.date/datetime,
None); each backend binds them natively and maps None -> SQL NULL.
"""

import os
from pathlib import Path

try:
    from dotenv import load_dotenv
    _repo = Path(__file__).resolve().parents[2]
    load_dotenv(_repo / ".env")
    load_dotenv(_repo / ".env.local", override=True)
except ImportError:
    pass

_DEFAULT_WALLET = str(Path.home() / "oracle_wallets" / "sqlclmcp")
WALLET = os.getenv("ORACLE_WALLET_PATH", os.getenv("TNS_ADMIN", _DEFAULT_WALLET))
ORA_DSN = os.getenv("DB_DSN", os.getenv("ORA_DSN", "prishivdb1_high"))
ORA_PWD = os.getenv("SCHEMA_PWD", os.getenv("ORA_SCHEMA_PWD", ""))
ORA_WPWD = os.getenv("ORACLE_WALLET_PWD", os.getenv("ORA_WPWD", ""))
PG = dict(
    host=os.getenv("PGHOST", "127.0.0.1"),
    port=int(os.getenv("PGPORT", "5432")),
    user=os.getenv("PGUSER", "postgres"),
    password=os.getenv("PGPASSWORD", os.getenv("DB_PASSWORD", "")),
)


def db_name(owner):
    return owner.lower()


class OracleDB:
    engine = "oracle"

    def __init__(self, owner):
        import oracledb
        self.con = oracledb.connect(user=owner, password=ORA_PWD, dsn=ORA_DSN,
                                    config_dir=WALLET, wallet_location=WALLET,
                                    wallet_password=ORA_WPWD)
        cur = self.con.cursor()
        for stmt in ("ALTER SESSION DISABLE PARALLEL DML",
                     "ALTER SESSION DISABLE PARALLEL QUERY",
                     "ALTER SESSION DISABLE PARALLEL DDL"):
            cur.execute(stmt)
        cur.close()

    def wipe(self, tables):
        cur = self.con.cursor()
        for t in tables:
            cur.execute(f"DELETE FROM {t}")
        self.con.commit()

    def insert(self, table, cols, rows):
        if not rows:
            return
        cur = self.con.cursor()
        binds = ",".join(f":{i}" for i in range(1, len(cols) + 1))
        cur.executemany(f"INSERT INTO {table} ({','.join(cols)}) VALUES ({binds})", rows)

    def count(self, table):
        cur = self.con.cursor()
        cur.execute(f"SELECT COUNT(*) FROM {table}")
        return cur.fetchone()[0]

    def commit(self):
        self.con.commit()

    def close(self):
        self.con.close()


class PostgresDB:
    engine = "postgres"

    def __init__(self, owner):
        import psycopg2
        self.con = psycopg2.connect(dbname=db_name(owner), **PG)
        self._execute_values = __import__("psycopg2.extras", fromlist=["execute_values"]).execute_values

    def wipe(self, tables):
        cur = self.con.cursor()
        for t in tables:
            cur.execute(f"DELETE FROM {t}")
        self.con.commit()

    def insert(self, table, cols, rows):
        if not rows:
            return
        cur = self.con.cursor()
        self._execute_values(
            cur, f"INSERT INTO {table} ({','.join(cols)}) VALUES %s", rows, page_size=2000)

    def count(self, table):
        cur = self.con.cursor()
        cur.execute(f"SELECT COUNT(*) FROM {table}")
        return cur.fetchone()[0]

    def commit(self):
        self.con.commit()

    def close(self):
        self.con.close()


class MySQLDB:
    engine = "mysql"

    def __init__(self, owner):
        import pymysql
        self.con = pymysql.connect(host=os.environ.get("MYSQL_HOST", "127.0.0.1"), port=int(os.environ.get("MYSQL_PORT", 3306)),
                                   user=os.environ.get("MYSQL_USER", "root"),
                                   password=os.environ.get("MYSQL_PWD_DRL", ""), database=db_name(owner),
                                   autocommit=False, local_infile=True)

    def wipe(self, tables):
        cur = self.con.cursor()
        cur.execute("SET FOREIGN_KEY_CHECKS=0")
        for t in tables:
            cur.execute(f"DELETE FROM `{t}`")
        cur.execute("SET FOREIGN_KEY_CHECKS=1")
        self.con.commit()

    def insert(self, table, cols, rows):
        if not rows:
            return
        cur = self.con.cursor()
        ph = ",".join(["%s"] * len(cols))
        sql = f"INSERT INTO `{table}` ({','.join(cols)}) VALUES ({ph})"
        for k in range(0, len(rows), 1000):          # chunk: stay under max_allowed_packet
            cur.executemany(sql, rows[k:k + 1000])

    def count(self, table):
        cur = self.con.cursor()
        cur.execute(f"SELECT COUNT(*) FROM `{table}`")
        return cur.fetchone()[0]

    def commit(self):
        self.con.commit()

    def close(self):
        self.con.close()


class SQLServerDB:
    engine = "sqlserver"

    def __init__(self, owner):
        import pymssql
        self.con = pymssql.connect(server="127.0.0.1", port="1433", user="SA",
                                   password=os.environ.get("MSSQL_SA_PWD", ""), database=db_name(owner),
                                   autocommit=False)
        self._has_identity = {}

    def _identity(self, table):
        if table not in self._has_identity:
            cur = self.con.cursor()
            cur.execute("SELECT OBJECTPROPERTY(OBJECT_ID(%s), 'TableHasIdentity')", (table,))
            self._has_identity[table] = bool(cur.fetchone()[0])
        return self._has_identity[table]

    def wipe(self, tables):
        cur = self.con.cursor()
        cur.execute("EXEC sp_MSforeachtable @command1='ALTER TABLE ? NOCHECK CONSTRAINT ALL'")
        for t in tables:
            cur.execute(f"DELETE FROM [{t}]")
        cur.execute("EXEC sp_MSforeachtable @command1='ALTER TABLE ? WITH CHECK CHECK CONSTRAINT ALL'")
        self.con.commit()

    def insert(self, table, cols, rows):
        if not rows:
            return
        cur = self.con.cursor()
        ident = self._identity(table)
        ph = ",".join(["%s"] * len(cols))
        collist = ",".join(f"[{c}]" for c in cols)
        sql = f"INSERT INTO [{table}] ({collist}) VALUES ({ph})"
        if ident:
            cur.execute(f"SET IDENTITY_INSERT [{table}] ON")
        for k in range(0, len(rows), 1000):
            cur.executemany(sql, rows[k:k + 1000])
        if ident:
            cur.execute(f"SET IDENTITY_INSERT [{table}] OFF")

    def count(self, table):
        cur = self.con.cursor()
        cur.execute(f"SELECT COUNT(*) FROM [{table}]")
        return cur.fetchone()[0]

    def commit(self):
        self.con.commit()

    def close(self):
        self.con.close()


_DEFAULT_SQLITE_DIR = str(Path(__file__).resolve().parents[2] / "data" / "sqlite")
SQLITE_DIR = os.getenv("SQLITE_DIR", _DEFAULT_SQLITE_DIR)


class SQLiteDB:
    """SQLite backend using stdlib sqlite3.

    Each schema owner maps to a single .sqlite file under SQLITE_DIR.
    The database is created if it does not exist; tables are created by DDL
    applied separately via generate_sqlite_schemas.py.
    """
    engine = "sqlite"

    def __init__(self, owner):
        import sqlite3
        db_path = Path(SQLITE_DIR) / f"{owner.lower()}.sqlite"
        db_path.parent.mkdir(parents=True, exist_ok=True)
        self.con = sqlite3.connect(str(db_path))
        self.con.row_factory = None  # return plain tuples
        self.con.execute("PRAGMA foreign_keys = ON")
        self.con.execute("PRAGMA journal_mode = WAL")

    def wipe(self, tables):
        cur = self.con.cursor()
        cur.execute("PRAGMA foreign_keys = OFF")
        for t in tables:
            cur.execute(f"DELETE FROM \"{t}\"")
        cur.execute("PRAGMA foreign_keys = ON")
        self.con.commit()

    def insert(self, table, cols, rows):
        if not rows:
            return
        cur = self.con.cursor()
        ph = ",".join(["?"] * len(cols))
        col_list = ",".join(f'"{c}"' for c in cols)
        sql = f"INSERT INTO \"{table}\" ({col_list}) VALUES ({ph})"
        for k in range(0, len(rows), 500):
            cur.executemany(sql, rows[k:k + 500])

    def count(self, table):
        cur = self.con.cursor()
        cur.execute(f"SELECT COUNT(*) FROM \"{table}\"")
        return cur.fetchone()[0]

    def commit(self):
        self.con.commit()

    def close(self):
        self.con.commit()
        self.con.close()


BACKENDS = {"oracle": OracleDB, "postgres": PostgresDB, "mysql": MySQLDB,
            "sqlserver": SQLServerDB, "sqlite": SQLiteDB}


def open_db(engine, owner):
    return BACKENDS[engine](owner)
