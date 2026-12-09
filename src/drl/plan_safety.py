"""Plan-safety compliance (PSC) with scan type and relation bound to the SAME plan node.

Replaces ``drl_telemetry_harness.plan_safety_compliant`` which (i) searched the whole
plan text for any scan marker and any hot-table substring independently, so a Seq Scan
on ``customers`` plus an Index Scan on ``orders`` was reported UNSAFE, and (ii) used the
regex ``ALL on <tbl>`` which can never match MySQL EXPLAIN output (serialized as JSON
arrays of rows, where full scans appear as ``type = 'ALL'``).
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any, Iterable

import sqlglot
from sqlglot import exp

# PostgreSQL node types that read every heap tuple of a base relation.
PG_FULL_SCAN_NODES = frozenset({"Seq Scan", "Parallel Seq Scan", "Sample Scan"})
# MySQL access types: ALL = full table scan; "index" = full index scan (opt-in).
MYSQL_FULL_SCAN_TYPES = frozenset({"ALL"})
MYSQL_TABULAR_COLUMNS = (
    "id", "select_type", "table", "partitions", "type", "possible_keys",
    "key", "key_len", "ref", "rows", "filtered", "Extra",
)
# MariaDB / MySQL <= 5.6 tabular EXPLAIN has no `partitions`/`filtered` columns.
MYSQL_TABULAR_COLUMNS_10 = (
    "id", "select_type", "table", "type", "possible_keys", "key", "key_len", "ref", "rows", "Extra",
)


def _to_float(x: Any) -> float | None:
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


@dataclass(frozen=True)
class ScanNode:
    relation: str          # base relation name (lower-case, schema stripped) or alias if unresolved
    alias: str | None
    access: str            # PG Node Type or MySQL access_type
    full_scan: bool
    est_rows: float | None = None


@dataclass
class PlanVerdict:
    checked: bool
    safe: bool
    violations: list[ScanNode] = field(default_factory=list)
    scans: list[ScanNode] = field(default_factory=list)
    error: str | None = None

    def __bool__(self) -> bool:  # convenience: `if plan_safety_compliant(...)`
        return self.checked and self.safe


def _strip_schema(name: str) -> str:
    return name.strip('`"').split(".")[-1].strip('`"').lower()


# ----------------------------------------------------------------- PostgreSQL
def pg_scan_nodes(plan: Any) -> list[ScanNode]:
    """Walk ``EXPLAIN (FORMAT JSON)`` output (list/dict/str) and return every scan node."""
    if isinstance(plan, str):
        plan = json.loads(plan)
    if isinstance(plan, list):
        roots = [p.get("Plan", p) for p in plan]
    elif isinstance(plan, dict):
        roots = [plan.get("Plan", plan)]
    else:
        raise TypeError(f"unsupported PG plan type {type(plan)!r}")
    if not roots or not all(isinstance(r, dict) and isinstance(r.get("Node Type"), str) for r in roots):
        raise ValueError("invalid PG plan root (missing Node Type)")
    out: list[ScanNode] = []
    stack = list(roots)
    while stack:
        node = stack.pop()
        rel = node.get("Relation Name")
        ntype = node.get("Node Type", "")
        if rel is not None:
            out.append(ScanNode(relation=_strip_schema(rel), alias=node.get("Alias"),
                                access=ntype, full_scan=ntype in PG_FULL_SCAN_NODES,
                                est_rows=node.get("Plan Rows")))
        stack.extend(node.get("Plans", []) or [])
    return out


_PG_TEXT_SCAN_RE = re.compile(
    r"(?P<type>Parallel Seq Scan|Seq Scan|Sample Scan|Index Only Scan|Index Scan|"
    r"Bitmap Heap Scan|Tid Scan|Tid Range Scan)"
    r"(?: using \S+)? on (?P<rel>[\w.\"]+)(?: (?P<alias>\w+))?"
)


def pg_text_scan_nodes(plan_text: str) -> list[ScanNode]:
    """Fallback for frozen ``EXPLAIN (FORMAT TEXT)`` plans: one plan node per line,
    so scan type and relation are taken from the same line (= same node)."""
    out = []
    for line in plan_text.splitlines():
        m = _PG_TEXT_SCAN_RE.search(line)
        if m:
            t = m.group("type")
            out.append(ScanNode(relation=_strip_schema(m.group("rel")), alias=m.group("alias"),
                                access=t, full_scan=t in PG_FULL_SCAN_NODES))
    return out


# ----------------------------------------------------------------------- MySQL
def _alias_map(sql: str | None, dialect: str = "mysql") -> dict[str, str]:
    """alias -> base table for every table reference in ``sql`` (MySQL EXPLAIN reports aliases)."""
    if not sql:
        return {}
    try:
        tree = sqlglot.parse_one(sql, read=dialect)
    except Exception:
        return {}
    m: dict[str, str] = {}
    for t in tree.find_all(exp.Table):
        base = t.name.lower()
        alias = (t.alias_or_name or base).lower()
        if alias in m and m[alias] != base:
            raise ValueError("alias reused for different base tables; scope-ambiguous MySQL plan")
        m[alias] = base
        m.setdefault(base, base)
    return m


def _mysql_json_walk(obj: Any, out: list[dict]) -> None:
    if isinstance(obj, dict):
        if "table_name" in obj and "access_type" in obj:
            out.append(obj)
        for v in obj.values():
            _mysql_json_walk(v, out)
    elif isinstance(obj, list):
        for v in obj:
            _mysql_json_walk(v, out)


def mysql_scan_nodes(plan: Any, sql: str | None = None,
                     full_scan_types: Iterable[str] = MYSQL_FULL_SCAN_TYPES,
                     columns: Iterable[str] | None = None) -> list[ScanNode]:
    """Accepts (1) ``EXPLAIN FORMAT=JSON`` (dict/str), (2) tabular EXPLAIN rows as a list
    of lists in MySQL 8 column order (what the legacy harness stored via json.dumps), or
    (3) a list of dicts keyed by column name. Each row/table object is ONE plan node."""
    full = {t.upper() for t in full_scan_types}
    if isinstance(plan, str):
        plan = json.loads(plan)
    aliases = _alias_map(sql)
    out: list[ScanNode] = []

    def add(table: str | None, access: str | None, rows: Any) -> None:
        if not table or table.startswith("<"):   # <derivedN>, <unionM,N>, <subqueryN>
            return
        a = table.strip("`").lower()
        acc = (access or "").upper()
        out.append(ScanNode(relation=aliases.get(a, a), alias=a, access=acc,
                            full_scan=acc in full,
                            est_rows=_to_float(rows)))

    if isinstance(plan, dict):
        objs: list[dict] = []
        _mysql_json_walk(plan, objs)
        for o in objs:
            add(o.get("table_name"), o.get("access_type"), o.get("rows_examined_per_scan"))
        if not objs and not ("query_block" in plan and "message" in str(plan["query_block"])):
            raise ValueError("invalid MySQL JSON plan")
        return out
    if isinstance(plan, list):
        if not plan:
            raise ValueError("empty MySQL plan rows")
        for row in plan:
            if isinstance(row, dict):
                add(row.get("table"), row.get("type"), row.get("rows"))
            elif isinstance(row, (list, tuple)):
                cols = tuple(columns) if columns else (
                    MYSQL_TABULAR_COLUMNS if len(row) == 12 else
                    MYSQL_TABULAR_COLUMNS_10 if len(row) == 10 else None)
                if cols is None:
                    raise ValueError(f"unknown tabular EXPLAIN layout ({len(row)} columns); pass columns=")
                r = dict(zip(cols, row))
                add(r.get("table"), r.get("type"), r.get("rows"))
        return out
    raise TypeError(f"unsupported MySQL plan type {type(plan)!r}")


# --------------------------------------------------------------------- verdict
def plan_safety_compliant(plan: Any, engine: str, hot_tables: Iterable[str], *,
                          sql: str | None = None, min_est_rows: float | None = None,
                          mysql_full_scan_types: Iterable[str] = MYSQL_FULL_SCAN_TYPES,
                          columns: Iterable[str] | None = None) -> PlanVerdict:
    """A plan is UNSAFE iff some single plan node performs a full scan of a hot relation
    (optionally only if its estimated rows >= ``min_est_rows``). A missing plan is
    *unchecked* (checked=False), never silently counted as safe or unsafe."""
    if plan is None or plan == "":
        return PlanVerdict(checked=False, safe=False, error="no plan")
    hot = {h.lower() for h in hot_tables}
    try:
        e = engine.lower()
        if e in ("postgres", "postgresql", "pg"):
            if isinstance(plan, str) and not plan.lstrip().startswith(("[", "{")):
                scans = pg_text_scan_nodes(plan)
                if not scans and not re.search(r"\b(Result|Values Scan|Function Scan)\b.*\(cost=",plan):
                    raise ValueError("unrecognized PG text plan")
            else:
                scans = pg_scan_nodes(plan)
        elif e == "mysql":
            scans = mysql_scan_nodes(plan, sql=sql, full_scan_types=mysql_full_scan_types, columns=columns)
        else:
            return PlanVerdict(checked=False, safe=False, error=f"unsupported engine {engine}")
    except Exception as exc:  # malformed plan -> unchecked
        return PlanVerdict(checked=False, safe=False, error=f"{type(exc).__name__}: {exc}")
    viol = [s for s in scans if s.full_scan and s.relation in hot
            and (min_est_rows is None or s.est_rows is None or s.est_rows >= min_est_rows)]
    return PlanVerdict(checked=True, safe=not viol, violations=viol, scans=scans)
