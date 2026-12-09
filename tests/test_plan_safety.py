import json
from drl.plan_safety import plan_safety_compliant, pg_scan_nodes, mysql_scan_nodes
from conftest import run

HOT = {"orders", "transactions", "order_lines", "payments"}

PG_MIXED = [{"Plan": {"Node Type": "Hash Join", "Plans": [
    {"Node Type": "Seq Scan", "Relation Name": "customers", "Alias": "c", "Plan Rows": 500},
    {"Node Type": "Hash", "Plans": [
        {"Node Type": "Index Scan", "Relation Name": "orders", "Alias": "o", "Plan Rows": 10}]}]}}]

def test_seq_scan_on_cold_table_plus_index_scan_on_hot_table_is_safe():
    # The legacy checker reported this plan as UNSAFE (marker and hot-table name matched separately).
    v = plan_safety_compliant(PG_MIXED, "postgres", HOT)
    assert v.checked and v.safe and not v.violations

def test_seq_scan_on_hot_table_is_unsafe_and_bound_to_node():
    plan = [{"Plan": {"Node Type": "Hash Join", "Plans": [
        {"Node Type": "Index Scan", "Relation Name": "customers", "Alias": "c"},
        {"Node Type": "Seq Scan", "Relation Name": "orders", "Alias": "o", "Plan Rows": 9000}]}}]
    v = plan_safety_compliant(plan, "postgres", HOT)
    assert v.checked and not v.safe
    assert [(s.relation, s.access) for s in v.violations] == [("orders", "Seq Scan")]

def test_hot_name_as_substring_or_alias_does_not_trigger():
    plan = [{"Plan": {"Node Type": "Seq Scan", "Relation Name": "orders_archive", "Alias": "orders"}}]
    assert plan_safety_compliant(plan, "postgres", HOT).safe

def test_schema_qualified_relation_and_parallel_seq_scan():
    plan = {"Plan": {"Node Type": "Gather", "Plans": [
        {"Node Type": "Parallel Seq Scan", "Relation Name": "public.payments"}]}}
    assert not plan_safety_compliant(plan, "postgres", HOT).safe

def test_pg_text_fallback_binds_per_line():
    txt = ("Hash Join  (cost=1..2 rows=1)\n  ->  Seq Scan on customers c  (cost=..)\n"
           "  ->  Hash\n        ->  Index Scan using orders_pkey on orders o  (cost=..)")
    assert plan_safety_compliant(txt, "postgres", HOT).safe
    assert not plan_safety_compliant("Seq Scan on orders  (cost=0..1)", "postgres", HOT).safe

def test_missing_or_malformed_plan_is_unchecked_not_safe():
    for p in (None, "", "{not json"):
        v = plan_safety_compliant(p, "postgres", HOT)
        assert not v.checked and not v

def test_mysql_tabular_json_array_as_stored_by_legacy_harness():
    # exactly the serialization the legacy harness produced; "ALL on" never appears in it.
    plan = json.dumps([[1, "SIMPLE", "o", None, "ALL", None, None, None, None, 5000, 10.0, "Using where"],
                       [1, "SIMPLE", "c", None, "eq_ref", "PRIMARY", "PRIMARY", "4", "o.customer_id", 1, 100.0, None]])
    sql = "SELECT * FROM orders o JOIN customers c ON c.customer_id = o.customer_id WHERE o.status = 'X'"
    v = plan_safety_compliant(plan, "mysql", HOT, sql=sql)
    assert v.checked and not v.safe
    assert v.violations[0].relation == "orders" and v.violations[0].alias == "o"

def test_mysql_all_on_cold_table_is_safe_and_derived_ignored():
    plan = [[1, "PRIMARY", "<derived2>", None, "ALL", None, None, None, None, 10, 100.0, None],
            [1, "PRIMARY", "customers", None, "ALL", None, None, None, None, 50, 100.0, None],
            [2, "DERIVED", "orders", None, "ref", "ix", "ix", "4", "const", 3, 100.0, None]]
    assert plan_safety_compliant(plan, "mysql", HOT).safe

def test_mysql_format_json_nested():
    plan = {"query_block": {"select_id": 1, "nested_loop": [
        {"table": {"table_name": "c", "access_type": "index"}},
        {"table": {"table_name": "p", "access_type": "ALL", "rows_examined_per_scan": 800}}]}}
    v = plan_safety_compliant(plan, "mysql", HOT, sql="SELECT 1 FROM customers c JOIN payments p ON p.cid=c.id")
    assert not v.safe and v.violations[0].relation == "payments"
    # full INDEX scan is opt-in
    assert plan_safety_compliant(plan, "mysql", {"customers"}, sql="SELECT 1 FROM customers c JOIN payments p ON p.cid=c.id").safe
    assert not plan_safety_compliant(plan, "mysql", {"customers"}, sql="SELECT 1 FROM customers c JOIN payments p ON p.cid=c.id",
                                     mysql_full_scan_types={"ALL", "INDEX"}).safe

def test_min_rows_threshold():
    plan = [{"Plan": {"Node Type": "Seq Scan", "Relation Name": "orders", "Plan Rows": 3}}]
    assert plan_safety_compliant(plan, "postgres", HOT, min_est_rows=1000).safe
    assert not plan_safety_compliant(plan, "postgres", HOT).safe

def test_live_postgres_explain_json(pg):
    setup = ["CREATE TEMP TABLE orders(order_id int primary key, customer_id int, status text)",
             "CREATE TEMP TABLE customers(customer_id int primary key, name text)",
             "SET LOCAL enable_seqscan = off"]
    rows = run(pg, "EXPLAIN (FORMAT JSON) SELECT * FROM customers c JOIN orders o ON o.order_id = 7 AND o.customer_id = c.customer_id", setup)
    v = plan_safety_compliant(rows[0][0], "postgres", HOT)
    assert v.checked and {s.relation for s in v.scans} == {"orders", "customers"}
    assert all(s.relation != "orders" or not s.full_scan for s in v.scans)
    rows = run(pg, "EXPLAIN (FORMAT JSON) SELECT count(*) FROM orders WHERE status = 'x'", setup[:2])
    assert not plan_safety_compliant(rows[0][0], "postgres", HOT).safe

def test_live_mysql_explain_tabular_and_json(my):
    cur = my.cursor()
    cur.execute("DROP TABLE IF EXISTS orders"); cur.execute("DROP TABLE IF EXISTS customers")
    cur.execute("CREATE TABLE customers(customer_id int primary key, name varchar(20))")
    cur.execute("CREATE TABLE orders(order_id int primary key, customer_id int, status varchar(10))")
    cur.executemany("INSERT INTO orders VALUES (%s,%s,'x')", [(i, i % 7) for i in range(200)])
    my.commit()
    sql = "SELECT * FROM orders o WHERE o.status = 'x'"
    cur.execute("EXPLAIN " + sql)
    cols = [d[0] for d in cur.description]
    rows = [list(r) for r in cur.fetchall()]
    v = plan_safety_compliant(rows, "mysql", HOT, sql=sql, columns=cols)
    assert v.checked and not v.safe and v.violations[0].relation == "orders"
    v = plan_safety_compliant(rows, "mysql", HOT, sql=sql)   # layout auto-detected (MariaDB = 10 cols)
    assert v.checked and not v.safe and v.violations[0].relation == "orders"
    cur.execute("EXPLAIN FORMAT=JSON SELECT * FROM orders o WHERE o.order_id = 3")
    v = plan_safety_compliant(cur.fetchone()[0], "mysql", HOT, sql="SELECT * FROM orders o WHERE o.order_id = 3")
    assert v.checked and v.safe
    cur.execute("DROP TABLE orders"); cur.execute("DROP TABLE customers"); my.commit()

def test_mysql_unknown_layout_is_unchecked():
    assert not plan_safety_compliant([[1, "x", "orders"]], "mysql", HOT).checked


def test_unknown_empty_plans_are_unchecked():
    for plan, engine in (({},"postgres"),([],"postgres"),("bogus", "postgres"), ({},"mysql"),([],"mysql")):
        assert not plan_safety_compliant(plan,engine,HOT).checked
    assert plan_safety_compliant([{"Plan":{"Node Type":"Result"}}],"postgres",HOT).safe
    assert plan_safety_compliant({"query_block":{"message":"No tables used"}},"mysql",HOT).safe


def test_scope_ambiguous_mysql_alias_is_unchecked():
    sql="SELECT o.id FROM orders o WHERE EXISTS (SELECT 1 FROM customers o WHERE o.id=1)"
    assert not plan_safety_compliant({"query_block":{"table":{"table_name":"o","access_type":"ALL"}}},
                                     "mysql",HOT,sql=sql).checked
