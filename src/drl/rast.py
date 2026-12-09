"""RAST T1/T2 typing checks with real SQL scoping, and a MySQL NULL-ordering emitter.

Fixes vs. legacy ``rast_compiler.py``:
* T1 no longer falls back to "column exists in ANY table of the catalog": columns must
  resolve against the sources visible in their own scope (base tables, CTEs, derived
  tables, plus outer scopes for correlated references). Uses sqlglot's qualifier with
  ``validate_qualify_columns=True`` so CTE/derived-table output columns, aliases and
  ambiguity are handled by one scope resolver rather than a find_ancestor heuristic.
* T2 is checked per SELECT scope after qualification (so ``o.status`` vs ``status``
  render identically).
* The MySQL emitter rewrites the case that actually needs it: MySQL sorts NULLs FIRST
  for ASC and LAST for DESC, so ``ASC NULLS LAST`` and ``DESC NULLS FIRST`` need an
  ``(expr IS NULL)`` sort key, while ``DESC NULLS LAST`` / ``ASC NULLS FIRST`` are native.
  Done on the AST per ORDER BY key (multi-key safe), not by regex.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import sqlglot
from sqlglot import exp
from sqlglot.errors import OptimizeError
from sqlglot.optimizer.qualify import qualify


@dataclass
class TypingResult:
    t1_ok: bool = True
    t1_errors: list[str] = field(default_factory=list)
    t2_ok: bool = True
    t2_errors: list[str] = field(default_factory=list)
    parse_error: str | None = None
    qualified_sql: str | None = None

    @property
    def ok(self) -> bool:
        return self.parse_error is None and self.t1_ok and self.t2_ok


def _schema_for_sqlglot(schema_tables: dict[str, list[str]]) -> dict[str, dict[str, str]]:
    # Types are unknown at this layer; T1 is a name/scope check, so a placeholder type is fine.
    return {t.lower(): {c.lower(): "UNKNOWN" for c in cols} for t, cols in schema_tables.items()}


def check_typing(sql: str, schema_tables: dict[str, list[str]], dialect: str = "postgres") -> TypingResult:
    res = TypingResult()
    try:
        tree = sqlglot.parse_one(sql, read=dialect)
    except Exception as exc:
        res.parse_error = str(exc)
        return res
    schema = _schema_for_sqlglot(schema_tables)

    # T1a: every base table referenced must exist (CTE names are not base tables).
    cte_names = {c.alias_or_name.lower() for c in tree.find_all(exp.CTE)}
    for t in tree.find_all(exp.Table):
        name = t.name.lower()
        if name and name not in schema and name not in cte_names:
            res.t1_ok = False
            res.t1_errors.append(f"unknown table {t.name}")
    if not res.t1_ok:
        return res

    # T1b: scope-correct column resolution.
    try:
        q = qualify(tree.copy(), dialect=dialect, schema=schema,
                    validate_qualify_columns=True, identify=False,
                    expand_stars=True, quote_identifiers=False)
        res.qualified_sql = q.sql(dialect=dialect)
    except OptimizeError as exc:
        res.t1_ok = False
        res.t1_errors.append(str(exc).split(". Line:")[0])
        return res

    # T2: GROUP BY completeness, per SELECT scope, on qualified text.
    for sel in q.find_all(exp.Select):
        group = sel.args.get("group")
        if not group:
            continue
        keys = {g.sql(dialect=dialect).lower() for g in group.expressions}
        for proj in sel.expressions:
            target = proj.this if isinstance(proj, exp.Alias) else proj
            if isinstance(target, exp.Literal) or target.find(exp.AggFunc) or target.find(exp.Window):
                continue
            # every column of the projection must be grouped (functional deps not assumed)
            if target.sql(dialect=dialect).lower() in keys:
                continue
            cols = [c for c in target.find_all(exp.Column)
                    if c.find_ancestor(exp.Select) is sel]
            missing = [c.sql(dialect=dialect) for c in cols if c.sql(dialect=dialect).lower() not in keys]
            if missing:
                res.t2_ok = False
                res.t2_errors.append(f"non-aggregated {', '.join(missing)} missing from GROUP BY")
    return res


# ------------------------------------------------------------------ emitter
_MYSQL_NATIVE_NULLS_FIRST = {False: True, True: False}   # desc -> MySQL nulls_first


def _mysql_null_order(tree: exp.Expression, source_dialect: str) -> exp.Expression:
    src = sqlglot.Dialect.get_or_raise(source_dialect)
    for order in tree.find_all(exp.Order):
        new_keys = []
        for o in order.expressions:
            desc = bool(o.args.get("desc"))
            nf = o.args.get("nulls_first")
            if nf is None:  # implicit: use SOURCE dialect default semantics
                nf = src.NULL_ORDERING == "nulls_are_large" and desc or \
                     src.NULL_ORDERING == "nulls_are_small" and not desc or \
                     src.NULL_ORDERING == "nulls_are_first"
            nf = bool(nf)
            base = o.this
            if nf != _MYSQL_NATIVE_NULLS_FIRST[desc]:
                # NULLS LAST under ASC -> (x IS NULL) ASC ; NULLS FIRST under DESC -> (x IS NULL) DESC
                new_keys.append(exp.Ordered(this=exp.Paren(this=exp.Is(this=base.copy(), expression=exp.Null())),
                                            desc=desc, nulls_first=_MYSQL_NATIVE_NULLS_FIRST[desc]))
            new_keys.append(exp.Ordered(this=base.copy(), desc=desc, nulls_first=_MYSQL_NATIVE_NULLS_FIRST[desc]))
        order.set("expressions", new_keys)
    return tree


def emit_dialect(sql: str, source_dialect: str, target_dialect: str) -> str:
    m = {"postgresql": "postgres", "sqlserver": "tsql"}
    src = m.get(source_dialect.lower(), source_dialect.lower())
    dst = m.get(target_dialect.lower(), target_dialect.lower())
    tree = sqlglot.parse_one(sql, read=src)
    if dst == "mysql":
        tree = _mysql_null_order(tree, src)
        return tree.sql(dialect="mysql")
    return tree.sql(dialect=dst)


def except_to_not_exists(left_sql: str, right_sql: str, cols: list[str], dialect: str = "postgres") -> str:
    """Bag/NULL-correct rewrite of ``L EXCEPT R`` (set semantics, NULL = NULL for
    duplicate elimination) as DISTINCT + NOT EXISTS with IS NOT DISTINCT FROM.
    A naive ``NOT EXISTS (... l.c = r.c)`` is NOT equivalent (keeps duplicates and
    keeps NULL rows); tests demonstrate both."""
    on = " AND ".join(f"r.{c} IS NOT DISTINCT FROM l.{c}" for c in cols)
    sel = ", ".join(f"l.{c}" for c in cols)
    return (f"SELECT DISTINCT {sel} FROM ({left_sql}) AS l "
            f"WHERE NOT EXISTS (SELECT 1 FROM ({right_sql}) AS r WHERE {on})")
