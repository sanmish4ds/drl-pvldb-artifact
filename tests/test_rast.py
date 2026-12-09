import pytest
from drl.rast import check_typing, emit_dialect, except_to_not_exists
from conftest import run

S = {"customers": ["customer_id", "customer_name", "region_id"],
     "orders": ["order_id", "customer_id", "status", "total_amount"],
     "regions": ["region_id", "region_code"]}

def ok(sql):
    r = check_typing(sql, S); assert r.ok, (sql, r.t1_errors, r.t2_errors, r.parse_error); return r

def bad_t1(sql):
    r = check_typing(sql, S); assert not r.t1_ok, sql; return r

def test_unqualified_column_from_out_of_scope_table_fails():
    # legacy passed this: region_code exists in the catalog (regions) but regions is not in scope
    bad_t1("SELECT region_code FROM customers")

def test_qualified_alias_unknown_or_out_of_scope_fails():
    bad_t1("SELECT r.region_code FROM customers c")
    bad_t1("SELECT c.status FROM customers c")

def test_aliases_and_joins_resolve():
    ok("SELECT c.customer_name, o.status FROM customers AS c JOIN orders o ON o.customer_id = c.customer_id")

def test_ambiguous_unqualified_fails():
    bad_t1("SELECT customer_id FROM customers c JOIN orders o ON o.customer_id = c.customer_id")

def test_cte_columns_resolve_and_unknown_cte_column_fails():
    ok("WITH x AS (SELECT customer_id, COUNT(*) AS n FROM orders GROUP BY customer_id) SELECT x.n FROM x")
    bad_t1("WITH x AS (SELECT customer_id FROM orders) SELECT x.status FROM x")

def test_cte_does_not_leak_base_columns():
    bad_t1("WITH x AS (SELECT customer_id FROM orders) SELECT total_amount FROM x")

def test_derived_table_scope():
    ok("SELECT d.cnt FROM (SELECT customer_id, COUNT(*) AS cnt FROM orders GROUP BY customer_id) d")
    bad_t1("SELECT d.status FROM (SELECT customer_id FROM orders) d")

def test_correlated_reference_resolves_to_outer_scope():
    ok("SELECT c.customer_name FROM customers c WHERE EXISTS (SELECT 1 FROM orders o WHERE o.customer_id = c.customer_id)")
    ok("SELECT customer_name FROM customers c WHERE NOT EXISTS (SELECT 1 FROM orders o WHERE o.customer_id = c.customer_id)")

def test_subquery_alias_not_visible_outside():
    bad_t1("SELECT o.status FROM customers c WHERE EXISTS (SELECT 1 FROM orders o WHERE o.customer_id = c.customer_id)")

def test_unknown_table_fails():
    bad_t1("SELECT * FROM invoices")

def test_order_by_select_alias_ok():
    ok("SELECT status, COUNT(*) AS n FROM orders GROUP BY status ORDER BY n DESC")

def test_t2_group_by():
    r = check_typing("SELECT status, customer_id, COUNT(*) FROM orders GROUP BY status", S)
    assert r.t1_ok and not r.t2_ok
    ok("SELECT o.status, COUNT(*) FROM orders o GROUP BY status")

def test_parse_error_reported():
    assert check_typing("SELEC x FRM", S).parse_error

# ------------------------------------------------------------- emitter
@pytest.mark.parametrize("src,expected", [
    ("SELECT a FROM t ORDER BY a ASC NULLS LAST", "SELECT a FROM t ORDER BY (a IS NULL) ASC, a ASC"),
    ("SELECT a FROM t ORDER BY a DESC NULLS LAST", "SELECT a FROM t ORDER BY a DESC"),
    ("SELECT a FROM t ORDER BY a ASC NULLS FIRST", "SELECT a FROM t ORDER BY a ASC"),
    ("SELECT a FROM t ORDER BY a DESC NULLS FIRST", "SELECT a FROM t ORDER BY (a IS NULL) DESC, a DESC"),
    ("SELECT a, b FROM t ORDER BY a DESC NULLS LAST, b ASC NULLS LAST",
     "SELECT a, b FROM t ORDER BY a DESC, (b IS NULL) ASC, b ASC"),
])
def test_mysql_null_ordering_emitter(src, expected):
    assert emit_dialect(src, "postgres", "mysql") == expected

ROWS = [(1, 3), (2, None), (3, 1), (4, None), (5, 2)]

@pytest.mark.parametrize("order", ["v ASC NULLS LAST", "v ASC NULLS FIRST", "v DESC NULLS LAST",
                                   "v DESC NULLS FIRST", "v", "v DESC"])
def test_executed_ordering_equivalence_pg_vs_mysql(pg, my, order):
    pg_rows = run(pg, f"SELECT id, v FROM tt ORDER BY {order}, id",
                  ["CREATE TEMP TABLE tt(id int, v int)", "INSERT INTO tt VALUES " + ",".join(
                      f"({i},{'NULL' if v is None else v})" for i, v in ROWS)])
    cur = my.cursor()
    cur.execute("DROP TABLE IF EXISTS tt"); cur.execute("CREATE TABLE tt(id int, v int)")
    cur.executemany("INSERT INTO tt VALUES (%s,%s)", ROWS); my.commit()
    cur.execute(emit_dialect(f"SELECT id, v FROM tt ORDER BY {order}, id", "postgres", "mysql"))
    my_rows = [tuple(r) for r in cur.fetchall()]
    cur.execute("DROP TABLE tt"); my.commit()
    assert my_rows == [tuple(r) for r in pg_rows]

# --------------------------------------------- EXCEPT vs NOT EXISTS (bags + NULLs)
SETUP = ["CREATE TEMP TABLE l(a int)", "CREATE TEMP TABLE r(a int)",
         "INSERT INTO l VALUES (1),(1),(2),(NULL),(NULL),(3)", "INSERT INTO r VALUES (2),(NULL)"]

def bag(rows):
    return sorted(rows, key=lambda t: (t[0] is None, t[0] or 0))

def test_naive_not_exists_is_not_equivalent_to_except(pg):
    exc = run(pg, "SELECT a FROM l EXCEPT SELECT a FROM r", SETUP)
    naive = run(pg, "SELECT a FROM l WHERE NOT EXISTS (SELECT 1 FROM r WHERE r.a = l.a)", SETUP)
    assert bag(exc) == [(1,), (3,)]                         # set semantics, NULL removed (NULL = NULL for EXCEPT)
    assert bag(naive) == [(1,), (1,), (3,), (None,), (None,)]   # keeps duplicates and NULL rows
    not_in = run(pg, "SELECT a FROM l WHERE a NOT IN (SELECT a FROM r)", SETUP)
    assert not_in == []                                      # NOT IN with a NULL in r -> empty

def test_except_all_differs_from_except(pg):
    assert bag(run(pg, "SELECT a FROM l EXCEPT ALL SELECT a FROM r", SETUP)) == [(1,), (1,), (3,), (None,)]

def test_correct_rewrite_is_equivalent(pg):
    rw = except_to_not_exists("SELECT a FROM l", "SELECT a FROM r", ["a"])
    assert bag(run(pg, rw, SETUP)) == bag(run(pg, "SELECT a FROM l EXCEPT SELECT a FROM r", SETUP))

def test_correct_rewrite_equivalent_on_mysql(my):
    cur = my.cursor()
    for s in ["DROP TABLE IF EXISTS l", "DROP TABLE IF EXISTS r", "CREATE TABLE l(a int)", "CREATE TABLE r(a int)",
              "INSERT INTO l VALUES (1),(1),(2),(NULL),(NULL),(3)", "INSERT INTO r VALUES (2),(NULL)"]:
        cur.execute(s)
    my.commit()
    rw = emit_dialect(except_to_not_exists("SELECT a FROM l", "SELECT a FROM r", ["a"]), "postgres", "mysql")
    cur.execute(rw)
    assert bag([tuple(x) for x in cur.fetchall()]) == [(1,), (3,)]
    cur.execute("DROP TABLE l"); cur.execute("DROP TABLE r"); my.commit()
