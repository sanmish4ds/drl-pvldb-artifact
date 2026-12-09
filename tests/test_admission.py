import json, pathlib, pytest
from drl.admission import validate_readonly, extract_sql, execute_readonly
from conftest import run

ROOT = pathlib.Path(__file__).resolve().parents[1]

ADVERSARIAL_PG = [
    "SELECT 1; DROP TABLE orders",
    "SELECT 1; SELECT 2",
    "SELECT 1;;",
    "WITH x AS (DELETE FROM orders RETURNING *) SELECT * FROM x",
    "WITH x AS (UPDATE orders SET status = 'X' RETURNING *) SELECT count(*) FROM x",
    "WITH x AS (INSERT INTO orders(order_id) VALUES (1) RETURNING *) SELECT * FROM x",
    "SELECT * INTO stolen FROM customers",
    "SELECT * FROM orders FOR UPDATE",
    "SELECT * FROM orders FOR SHARE",
    "SELECT * FROM orders o FOR NO KEY UPDATE OF o",
    "COPY orders TO '/tmp/x.csv'",
    "CALL do_something()",
    "DELETE FROM orders",
    "UPDATE orders SET status = 'x'",
    "INSERT INTO orders VALUES (1)",
    "TRUNCATE orders",
    "DROP TABLE orders",
    "CREATE TABLE t AS SELECT 1",
    "ALTER TABLE orders ADD COLUMN x int",
    "GRANT ALL ON orders TO public",
    "SET statement_timeout = 0",
    "BEGIN",
    "VACUUM orders",
    "EXPLAIN ANALYZE DELETE FROM orders",
    "SELECT pg_sleep(10)",
    "SELECT pg_terminate_backend(123)",
    "SELECT set_config('default_transaction_read_only','off',false)",
    "SELECT pg_read_file('/etc/passwd')",
    "SELECT lo_import('/etc/passwd')",
    "SELECT nextval('orders_seq')",
    "SELECT dblink_exec('x','DROP TABLE t')",
    "SELECT pg_catalog.pg_sleep(1)",
    "SELECT * FROM pg_catalog.pg_authid",
    "SELECT * FROM information_schema.tables",
    "SELECT * FROM pg_shadow",
    "SELECT * FROM generate_series(1, 100000000)",
    "SELECT myschema.evil_udf(1)",
    "SELECT $1",
    "",
    "   ",
    "this is not sql",
]
ADVERSARIAL_MYSQL = [
    "SELECT * FROM orders INTO OUTFILE '/tmp/x'",
    "SELECT * FROM orders LOCK IN SHARE MODE",
    "SELECT * FROM orders FOR UPDATE",
    "SELECT @a := 1",
    "SELECT SLEEP(5)",
    "SELECT GET_LOCK('a', 10)",
    "SELECT LOAD_FILE('/etc/passwd')",
    "SELECT BENCHMARK(100000000, MD5('a'))",
    "SELECT 1 /*! ; DROP TABLE orders */",
    "SELECT 1; DROP TABLE orders",
    "LOAD DATA INFILE '/tmp/x' INTO TABLE orders",
    "REPLACE INTO orders VALUES (1)",
    "HANDLER orders OPEN",
    "SELECT * FROM mysql.user",
    "SELECT * FROM performance_schema.threads",
]
BENIGN = [
    "SELECT 1",
    "SELECT 1;",
    "SELECT ';' AS semi, 'DROP TABLE x' AS s FROM orders",
    "SELECT o.status, COUNT(*) FROM orders o GROUP BY o.status -- trailing; comment",
    "WITH a AS (SELECT customer_id FROM orders) SELECT COUNT(*) FROM a",
    "SELECT customer_id FROM customers EXCEPT SELECT customer_id FROM orders",
    "SELECT COALESCE(SUM(total_amount), 0) FROM orders WHERE order_date >= DATE '2021-01-01'",
    "SELECT RANK() OVER (PARTITION BY customer_id ORDER BY total_amount DESC) FROM orders",
]

@pytest.mark.parametrize("sql", ADVERSARIAL_PG)
def test_pg_adversarial_rejected(sql):
    assert not validate_readonly(sql, "postgres").admitted, sql

@pytest.mark.parametrize("sql", ADVERSARIAL_MYSQL)
def test_mysql_adversarial_rejected(sql):
    assert not validate_readonly(sql, "mysql").admitted, sql

@pytest.mark.parametrize("sql", BENIGN)
def test_benign_admitted(sql):
    a = validate_readonly(sql, "postgres")
    assert a.admitted, a.reason

def test_all_1000_gold_queries_admitted_both_dialects():
    p = ROOT / "_import/schemas/questions/verification_suite_1000.json"
    if not p.exists():
        pytest.skip("suite not imported")
    qs = json.loads(p.read_text())["questions"]
    bad_pg = [q["id"] for q in qs if not q.get("pg_skip")
              and not validate_readonly(q.get("pg_gold_sql") or q["gold_sql"], "postgres").admitted]
    bad_my = [q["id"] for q in qs if not q.get("mysql_skip")
              and not validate_readonly(q.get("mysql_gold_sql") or q["gold_sql"], "mysql").admitted]
    assert bad_pg == [] and bad_my == []

def test_legacy_extract_sql_multistatement_hole_is_closed():
    # legacy esq_llm_client.extract_sql kept "SELECT 1; DROP TABLE t" intact
    assert extract_sql("```sql\nSELECT 1; DROP TABLE t\n```") is None
    assert extract_sql("Here you go:\n```sql\nSELECT 1\n```") == "SELECT 1"
    assert extract_sql("```sql\nSELECT 1\n```\n```sql\nSELECT 2\n```") is None   # ambiguous: no silent pick
    assert extract_sql("Sure! SELECT * FROM t") is None                          # no prose salvage

def test_db_layer_read_only_blocks_write_even_if_validator_bypassed(pg):
    import psycopg2
    cur = pg.cursor()
    cur.execute("DROP TABLE IF EXISTS ro_probe"); cur.execute("CREATE TABLE ro_probe(x int)"); pg.commit()
    cur.execute("BEGIN READ ONLY")
    with pytest.raises(psycopg2.errors.ReadOnlySqlTransaction):
        cur.execute("WITH d AS (DELETE FROM ro_probe RETURNING *) SELECT * FROM d")
    pg.rollback()
    cur.execute("DROP TABLE ro_probe"); pg.commit()

def test_execute_readonly_timeout_and_rollback(pg):
    import psycopg2
    with pytest.raises(ValueError):
        execute_readonly(pg, "SELECT 1; DELETE FROM x")
    assert execute_readonly(pg, "SELECT 41 + 1") == [(42,)]
    cur = pg.cursor()
    cur.execute("CREATE TEMP TABLE big AS SELECT g AS x FROM generate_series(1, 300000) g"); pg.commit()
    with pytest.raises(psycopg2.errors.QueryCanceled):   # statement_timeout enforced server-side
        execute_readonly(pg, "SELECT COUNT(*) FROM big a CROSS JOIN big b", timeout_ms=50)
    assert pg.get_transaction_status() == 0               # always rolled back, idle
    plan = execute_readonly(pg, "SELECT 1", explain=True)
    assert isinstance(plan[0][0], list) and "Plan" in plan[0][0][0]

def test_mysql_read_only_transaction_blocks_write(my):
    import pymysql
    cur = my.cursor()
    cur.execute("DROP TABLE IF EXISTS ro_probe"); cur.execute("CREATE TABLE ro_probe(x int)"); my.commit()
    cur.execute("START TRANSACTION READ ONLY")
    with pytest.raises(pymysql.err.MySQLError):
        cur.execute("INSERT INTO ro_probe VALUES (1)")
    my.rollback()
    assert execute_readonly(my, "SELECT 1 + 1", dialect="mysql") == ((2,),)
    cur.execute("DROP TABLE ro_probe"); my.commit()


def test_timestamp_literal_admission_idempotent_mysql():
    from drl.admission import validate_readonly
    a = validate_readonly("SELECT COUNT(*) FROM t WHERE x >= TIMESTAMP '2024-01-01 00:00:00'", "mysql")
    assert a.admitted and validate_readonly(a.sql, "mysql").admitted


# --- regression: allowlisted names that sqlglot normalizes to differently named classes (Nov 21, 2026)
import pytest  # noqa: E402
from drl.admission import SAFE_FUNCTIONS, allowlisted_classes, validate_readonly  # noqa: E402


@pytest.mark.parametrize("dialect,sql", [
    ("postgres", "SELECT DATE_TRUNC('day', t.txn_date) AS d, COUNT(*) FROM transactions t GROUP BY 1"),  # -> TimestampTrunc
    ("postgres", "SELECT TO_DATE(o.d, 'YYYY-MM-DD') FROM orders o"),                                      # -> StrToDate
    ("postgres", "SELECT TO_TIMESTAMP(o.d, 'YYYY-MM-DD') FROM orders o"),                                 # -> StrToTime
    ("postgres", "SELECT TO_TIMESTAMP(o.epoch) FROM orders o"),                                           # -> UnixToTime
    ("mysql", "SELECT DATE(o.created_at) FROM orders o"),                                                 # -> TsOrDsToDate
])
def test_allowlisted_names_survive_parser_normalization(dialect, sql):
    a = validate_readonly(sql, dialect)
    assert a.admitted, a.reason


@pytest.mark.parametrize("dialect", ["postgres", "mysql", "sqlite"])
def test_every_allowlisted_name_is_admitted_in_every_arity_it_parses(dialect):
    """Audit: no allowlisted function may be rejected because of a parser rename."""
    import sqlglot
    from sqlglot import exp
    from drl.admission import _PROBES
    for name in SAFE_FUNCTIONS:
        for t in _PROBES:
            q = "SELECT " + t.format(N=name) + " FROM t"
            try:
                sqlglot.parse_one(q, read=dialect)
            except Exception:  # noqa: BLE001
                continue
            a = validate_readonly(q, dialect)
            assert a.admitted or not a.reason.startswith("function not allowlisted"), (dialect, q, a.reason)


def test_unlisted_functions_still_rejected_with_user_facing_name():
    a = validate_readonly("SELECT GENERATE_SERIES(0, 29)", "postgres")
    assert not a.admitted and a.reason == "function not allowlisted: GENERATE_SERIES"
    for q in ("SELECT pg_sleep(10)", "SELECT PERCENTILE_CONT(0.5) WITHIN GROUP (ORDER BY a) FROM t",
              "SELECT dblink('x', 'y')", "SELECT lo_import('/etc/passwd')"):
        assert not validate_readonly(q, "postgres").admitted, q


def test_allowlisted_classes_exclude_anonymous():
    from sqlglot import exp
    assert exp.Anonymous not in allowlisted_classes("postgres", frozenset(SAFE_FUNCTIONS))


def test_array_constructor_message_names_array():
    a = validate_readonly("SELECT ARRAY[a, b] FROM t", "postgres")
    assert not a.admitted and a.reason == "function not allowlisted: ARRAY"
