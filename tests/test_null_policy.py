import json, pathlib, re, pytest
import sqlglot
from drl.null_policy import apply_null_safeguards, NullPolicy
from conftest import run

ROOT = pathlib.Path(__file__).resolve().parents[1]
SUM0 = NullPolicy(sum_result_zero=True)

# The legacy B3 rewrite, reproduced verbatim to pin the regression.
LEGACY_AGG_RE = re.compile(r"\b(SUM|AVG|MIN|MAX)\s*\(\s*(?!COALESCE)([a-z_][a-z0-9_]*)", re.I)
def legacy(sql):
    return LEGACY_AGG_RE.sub(lambda m: f"{m.group(1)}(COALESCE({m.group(2)}, 0)", sql)

def test_legacy_regex_corrupts_sql():
    assert legacy("SELECT SUM(o.amount) FROM orders o") == "SELECT SUM(COALESCE(o, 0).amount) FROM orders o"
    assert legacy("SELECT SUM(DISTINCT amount) FROM t") == "SELECT SUM(COALESCE(DISTINCT, 0) amount) FROM t"
    assert legacy("SELECT MAX(created_at) FROM t") == "SELECT MAX(COALESCE(created_at, 0)) FROM t"

def test_default_policy_is_identity():
    for s in ["SELECT SUM(o.amount) FROM orders o", "SELECT AVG(x) FROM t", "SELECT MAX(d) FROM t"]:
        assert sqlglot.parse_one(apply_null_safeguards(s)) == sqlglot.parse_one(s)

def test_sum_qualified_column_wrapped_outside():
    assert apply_null_safeguards("SELECT SUM(c.amount) AS s FROM c", policy=SUM0) == \
        "SELECT COALESCE(SUM(c.amount), 0) AS s FROM c"

def test_sum_distinct_preserved():
    assert apply_null_safeguards("SELECT SUM(DISTINCT amount) FROM t", policy=SUM0) == \
        "SELECT COALESCE(SUM(DISTINCT amount), 0) FROM t"

def test_avg_min_max_untouched_under_sum_policy():
    s = "SELECT AVG(x), MIN(x), MAX(created_at) FROM t"
    assert apply_null_safeguards(s, policy=SUM0) == s

def test_avg_inner_policy_is_explicit_opt_in_only():
    s = "SELECT AVG(x) FROM t"
    assert apply_null_safeguards(s, policy=NullPolicy(avg_null_inputs_zero=True)) == "SELECT AVG(COALESCE(x, 0)) FROM t"
    with pytest.raises(ValueError):
        apply_null_safeguards("SELECT AVG(DISTINCT x) FROM t", policy=NullPolicy(avg_null_inputs_zero=True))

def test_no_double_wrap_and_window_untouched():
    assert apply_null_safeguards("SELECT COALESCE(SUM(x), 0) FROM t", policy=SUM0) == "SELECT COALESCE(SUM(x), 0) FROM t"
    s = "SELECT SUM(x) OVER (PARTITION BY g) FROM t"
    assert apply_null_safeguards(s, policy=SUM0) == s

def test_having_and_subquery_rewritten_and_parse():
    out = apply_null_safeguards("SELECT g FROM t GROUP BY g HAVING SUM(t.v) > (SELECT SUM(v) FROM u)", policy=SUM0)
    assert out.count("COALESCE(SUM(") == 2
    sqlglot.parse_one(out)

def test_multi_statement_rejected():
    with pytest.raises(ValueError):
        apply_null_safeguards("SELECT 1; SELECT 2")

def test_rewrite_never_breaks_any_gold_query():
    """Legacy B3 lost 1000->946 (PG) gold plans because rewritten SQL failed to parse/plan.
    The AST rewrite must keep 100% parseable on both dialects."""
    p = ROOT / "_import/schemas/questions/verification_suite_1000.json"
    if not p.exists():
        pytest.skip("suite not imported")
    qs = json.loads(p.read_text())["questions"]
    changed = 0
    for q in qs:
        for d, k, skip in (("postgres", "pg_gold_sql", "pg_skip"), ("mysql", "mysql_gold_sql", "mysql_skip")):
            if q.get(skip):
                continue
            s = q.get(k) or q["gold_sql"]
            out = apply_null_safeguards(s, d, SUM0)
            sqlglot.parse_one(out, read=d)
            changed += out != sqlglot.parse_one(s, read=d).sql(dialect=d)
    assert changed > 0

SETUP_PG = ["CREATE TEMP TABLE t(g int, amount numeric, d date)",
            "INSERT INTO t VALUES (1, 10, '2024-01-01'), (1, 10, NULL), (1, NULL, '2024-02-01'), (2, NULL, NULL), (2, NULL, NULL)"]

@pytest.mark.parametrize("sql,expected", [
    ("SELECT g, SUM(amount) FROM t GROUP BY g ORDER BY g", [(1, 20), (2, 0)]),          # all-NULL group -> 0 (policy)
    ("SELECT g, SUM(DISTINCT amount) FROM t GROUP BY g ORDER BY g", [(1, 10), (2, 0)]),
    ("SELECT SUM(amount) FROM t WHERE g = 99", [(0,)]),                                  # empty input -> 0 (policy)
    ("SELECT g, AVG(amount) FROM t GROUP BY g ORDER BY g", [(1, 10), (2, None)]),       # AVG semantics unchanged
    ("SELECT g, MAX(d) FROM t GROUP BY g ORDER BY g", [(1, __import__('datetime').date(2024, 2, 1)), (2, None)]),
])
def test_executed_semantics_postgres(pg, sql, expected):
    out = apply_null_safeguards(sql, "postgres", SUM0)
    got = run(pg, out, SETUP_PG)
    assert [tuple(None if v is None else (float(v) if not hasattr(v, 'year') else v) for v in r) for r in got] == \
           [tuple(None if v is None else (float(v) if not hasattr(v, 'year') else v) for v in r) for r in expected]

def test_identity_policy_preserves_executed_results_postgres(pg):
    for s in ["SELECT g, SUM(amount), AVG(amount), MAX(d), COUNT(amount) FROM t GROUP BY g ORDER BY g",
              "SELECT SUM(amount) FROM t WHERE g = 99"]:
        assert run(pg, apply_null_safeguards(s), SETUP_PG) == run(pg, s, SETUP_PG)

def test_executed_semantics_mysql(my):
    cur = my.cursor()
    cur.execute("DROP TABLE IF EXISTS tnull")
    cur.execute("CREATE TABLE tnull(g int, amount decimal(10,2))")
    cur.execute("INSERT INTO tnull VALUES (1,10),(1,NULL),(2,NULL)"); my.commit()
    out = apply_null_safeguards("SELECT g, SUM(tnull.amount) FROM tnull GROUP BY g ORDER BY g", "mysql", SUM0)
    cur.execute(out)
    assert [(g, float(s)) for g, s in cur.fetchall()] == [(1, 10.0), (2, 0.0)]
    cur.execute("DROP TABLE tnull"); my.commit()
