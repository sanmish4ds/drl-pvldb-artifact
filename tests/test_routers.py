import networkx as nx

from drl.routers import (BM25Tables, build_contexts, drl_route, gold_join_columns, gold_tables, lex_topk_budget,
                         min_join_safe_size, ntok, parse_context, route_metrics, set_metrics)
from drl.context import serialize_context

T = {"customers": ["customer_id", "customer_name", "region_id"], "orders": ["order_id", "customer_id", "total"],
     "regions": ["region_id", "country"], "audit_log": ["log_id", "event"], "order_lines": ["order_id", "sku", "qty"]}
G = nx.Graph([("orders", "customers"), ("customers", "regions"), ("order_lines", "orders")])
G.add_node("audit_log")
SQL = "SELECT c.customer_name, SUM(o.total) FROM customers c JOIN orders o ON o.customer_id = c.customer_id GROUP BY 1"


def test_gold_tables_and_join_cols_ignore_ctes():
    assert gold_tables("WITH x AS (SELECT * FROM orders) SELECT * FROM x JOIN regions r ON 1=1") == {"orders", "regions"}
    assert gold_join_columns(SQL) == {("orders", "customer_id"), ("customers", "customer_id")}


def test_drl_route_and_lex_budget():
    sel = drl_route(T, G, "total order value per customer name", None, 3)
    assert {"customers", "orders"} <= set(sel) and len(sel) <= 3
    budget = ntok(serialize_context({t: T[t] for t in sel}))
    lex = lex_topk_budget(BM25Tables(T), T, "total order value per customer name", budget)
    assert ntok(serialize_context({t: T[t] for t in lex})) <= budget or len(lex) == 1


def test_route_metrics_and_parse_context():
    ctx = serialize_context({t: T[t] for t in ("customers", "orders", "audit_log")})
    assert set(parse_context(ctx)) == {"customers", "orders", "audit_log"}
    m = route_metrics(ctx, SQL, G)
    assert m.covering and m.recall == 1.0 and m.join_safe and not m.minimal and m.excess == 1
    assert m.join_cols_retained == m.join_cols_total == 2
    m2 = route_metrics(serialize_context({"orders": T["orders"]}), SQL, G)
    assert m2.recall == 0.5 and not m2.covering and not m2.join_safe


def test_min_join_safe_size_bridge():
    assert min_join_safe_size({"orders", "regions"}, G) == 3
    s = set_metrics({"orders", "customers", "regions"}, {"orders", "regions"}, G)
    assert s["join_safe"] and s["minimal"] and s["recall"] == 1.0


def test_build_contexts_setups():
    c = build_contexts("total per customer name", SQL, T, G, "customers(customer_id)", {"X": "customers"})
    assert set(c) == {"B0", "B1", "B2", "B3", "B2NH", "LEX", "ORACLE"}
    assert c["B3"] == c["B2"] and set(parse_context(c["ORACLE"])) == {"customers", "orders"}
