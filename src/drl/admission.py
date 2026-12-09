"""Fail-closed SQL admission. AST validation is defense in depth, NOT a sandbox.
Only single SELECT/UNION/INTERSECT/EXCEPT queries, no writes/locks/commands,
no unknown functions or external table sources. DB READ ONLY role + transaction
and resource limits are mandatory. The allowlist intentionally sacrifices recall.
"""
from dataclasses import dataclass
import re
import logging
import functools
import sqlglot
from sqlglot import exp, TokenType

SAFE_FUNCTIONS = frozenset('''ABS AVG CAST CEIL CEILING COALESCE CONCAT CONCAT_WS COUNT
CURRENT_DATE CURRENT_TIMESTAMP TIMESTAMP DATE DATE_ADD DATE_DIFF DATE_SUB DATE_TRUNC DATEDIFF
EXTRACT FLOOR GREATEST IF LEAST LENGTH LOWER MAX MIN NULLIF POWER ROUND ROW_NUMBER
RANK DENSE_RANK LAG LEAD SUM SUBSTRING TRIM UPPER STRFTIME TIME_TO_STR YEAR MONTH DAY
STDDEV STDDEV_POP STDDEV_SAMP VARIANCE VARIANCE_POP VAR_POP VAR_SAMP GROUP_CONCAT ARRAY_AGG
STRING_AGG TO_CHAR TO_DATE TO_TIMESTAMP TRY_CAST NTILE PERCENT_RANK CUME_DIST
FIRST_VALUE LAST_VALUE NTH_VALUE'''.split())
# sqlglot models boolean connectives / CASE / EXISTS as Func subclasses: structural, not calls.
STRUCTURAL_FUNCS = frozenset('AND OR NOT XOR EXISTS CASE IF'.split())
SYSTEM_SCHEMAS = frozenset('pg_catalog information_schema mysql performance_schema sys pg_toast'.split())
BANNED_NODE_NAMES = frozenset('''Into Lock Insert Update Delete Merge Create Drop Alter
TruncateTable Command Copy Call Execute Set Use Grant Revoke Transaction Commit Rollback
LoadData Cache Uncache Analyze Vacuum Pragma Attach Detach Export Import PropertyEQ
Parameter SessionParameter Placeholder NextValueFor WithTableHint UDTF Lateral'''.split())

# sqlglot normalizes some function names into internal expression classes whose sql_name differs
# from the name the user wrote, and the mapping is dialect-specific (e.g. PostgreSQL DATE_TRUNC ->
# TimestampTrunc "TIMESTAMP_TRUNC", TO_DATE -> StrToDate, TO_TIMESTAMP -> StrToTime/UnixToTime;
# MySQL DATE -> TsOrDsToDate). The allowlist is written in user-facing names, so we admit a parsed
# function node iff its expression CLASS is one that an allowlisted name parses to in this dialect.
# The classes are derived by parsing each allowlisted name at several arities (no hand-kept alias list).
_PROBES = ("{N}(a)", "{N}(a, b)", "{N}(a, b, c)", "{N}('day', a)", "{N}(a AS INT)",
           "{N}(a, INTERVAL 1 DAY)", "{N}()", "{N}(YEAR FROM a)")


@functools.lru_cache(maxsize=None)
def allowlisted_classes(dialect: str, names: frozenset) -> frozenset:
    """Expression classes that the allowlisted names parse to in `dialect` (Anonymous excluded)."""
    out = set()
    for name in names:
        for t in _PROBES:
            try:
                e = sqlglot.parse_one("SELECT " + t.format(N=name), read=dialect).expressions[0]
            except Exception:  # noqa: BLE001 - arity not accepted by this dialect
                continue
            # walk the whole probe tree: the parser may also synthesize wrapper nodes around an
            # allowlisted call (e.g. SQLite STRFTIME(fmt) -> TimeToStr(TsOrDsToTimestamp(CURRENT_TIMESTAMP)));
            # the probes contain no other function calls, so every Func found came from `name`.
            for f in e.find_all(exp.Func):
                if not isinstance(f, exp.Anonymous):
                    out.add(type(f))
    return frozenset(out)


def _display_name(n, dialect):
    """Name as the dialect spells it (for messages), not sqlglot's internal class name."""
    if isinstance(n, exp.Anonymous):
        return n.name.upper()
    try:
        return re.split(r"[(\[]", n.sql(dialect=dialect), maxsplit=1)[0].strip().upper() or n.sql_name().upper()
    except Exception:  # noqa: BLE001
        return n.sql_name().upper()


@dataclass(frozen=True)
class Admission:
    admitted: bool
    reason: str
    sql: str | None = None     # sqlglot-regenerated text (analysis only)
    text: str | None = None    # submitted text, trimmed, one trailing ';' removed: what is EXECUTED


def validate_readonly(sql: str, dialect='postgres', extra_safe_functions=(), check_functions=True) -> Admission:
    if not isinstance(sql,str) or not sql.strip():
        return Admission(False,'empty SQL')
    try:
        # Permit ONE terminal delimiter only; tokenization respects strings/comments.
        tokens = sqlglot.Dialect.get_or_raise(dialect).tokenize(sql)
        semis=[i for i,t in enumerate(tokens) if t.token_type==TokenType.SEMICOLON]
        if semis and semis != [len(tokens)-1]:
            return Admission(False,'multi-statement/delimiter')
        # MySQL executable comments are not ordinary comments to the server.
        if re.search(r'/\*\s*(?:!|M!)',sql,re.I):
            return Admission(False,'executable comment')
        trees=sqlglot.parse(sql,read=dialect)  # default ErrorLevel.IMMEDIATE: any parse error -> reject
        if len(trees)!=1 or trees[0] is None:
            return Admission(False,'not exactly one statement')
        tree=trees[0]
        if not isinstance(tree,(exp.Select,exp.Union,exp.Intersect,exp.Except)):
            return Admission(False,'root is not a query')
        safe=SAFE_FUNCTIONS | {x.upper() for x in extra_safe_functions}
        for n in tree.walk():
            if type(n).__name__ in BANNED_NODE_NAMES or isinstance(n,(exp.DDL,exp.DML)):
                return Admission(False,f'forbidden AST: {type(n).__name__}')
            if isinstance(n,exp.Table):
                if not isinstance(n.this,exp.Identifier):
                    return Admission(False,'non-relation table source')
                if (n.db or '').lower() in SYSTEM_SCHEMAS or n.name.lower().startswith('pg_'):
                    return Admission(False,'system catalog access')
            # Qualified UDFs are not admitted even if their name resembles a builtin.
            if isinstance(n,exp.Dot) and n.find(exp.Func):
                return Admission(False,'qualified function')
            if check_functions and isinstance(n,exp.Func):
                name=n.name.upper() if isinstance(n,exp.Anonymous) else n.sql_name().upper()
                if name in safe or name in STRUCTURAL_FUNCS:
                    continue
                if not isinstance(n,exp.Anonymous) and type(n) in allowlisted_classes(dialect,frozenset(safe)):
                    continue
                return Admission(False,f'function not allowlisted: {_display_name(n,dialect)}')
        text=sql.strip()
        if text.endswith(';'):
            text=text[:-1].rstrip()
        return Admission(True,'AST admitted (DB enforcement still required)',tree.sql(dialect=dialect),text)
    except Exception as e:
        return Admission(False,f'parse/validation error: {e}')


def extract_sql(text: str, dialect='postgres', check_functions=True) -> str | None:
    """A single fenced block or exact SQL only. No prefix salvage, no schema stripping.
    Caller must persist raw_response BEFORE calling this function."""
    blocks=re.findall(r'```(?:sql)?\s*(.*?)```',text,re.I|re.S)
    if len(blocks)>1:
        return None
    raw=blocks[0].strip() if blocks else text.strip()
    a=validate_readonly(raw,dialect,check_functions=check_functions)
    return a.text if a.admitted else None


def execute_readonly(conn, sql: str, dialect='postgres', timeout_ms=5000, explain=False, canonical=False,
                     check_functions=True):
    """DB-API PostgreSQL/MySQL adapter. Requires a fresh connection (no active txn).
    Uses server-side read-only + timeout, always ROLLBACK; never EXPLAIN ANALYZE.
    Roles must have SELECT only, no CREATE TEMP, UDF/extension/OS/network privileges.
    MySQL read-only txn alone permits TEMP-table writes: AST + role policy still apply.
    """
    a=validate_readonly(sql,dialect,check_functions=check_functions)
    if not a.admitted:
        raise ValueError(a.reason)
    run_sql=a.sql if canonical else a.text   # default: execute the submitted text
    timeout_ms=int(timeout_ms)
    if not 1 <= timeout_ms <= 600000:
        raise ValueError('timeout_ms out of bounds')
    cur=conn.cursor()
    try:
        if dialect=='postgres':
            cur.execute('BEGIN READ ONLY')
            cur.execute(f'SET LOCAL statement_timeout = {timeout_ms}')
            cur.execute(f'SET LOCAL lock_timeout = {min(timeout_ms,1000)}')
            stmt=('EXPLAIN (FORMAT JSON) ' if explain else '')+run_sql
        elif dialect=='mysql':
            cur.execute('SELECT VERSION()')
            if 'mariadb' in str(cur.fetchone()[0]).lower():   # MariaDB: seconds, any statement
                cur.execute(f'SET SESSION max_statement_time = {timeout_ms/1000:.3f}')
            else:                                             # MySQL 8: ms, SELECT only
                cur.execute(f'SET SESSION MAX_EXECUTION_TIME = {timeout_ms}')
            conn.rollback()
            cur.execute('START TRANSACTION READ ONLY')
            stmt=('EXPLAIN FORMAT=JSON ' if explain else '')+run_sql
        else:
            raise ValueError('DB adapter supports postgres/mysql only')
        cur.execute(stmt)
        return cur.fetchall()
    finally:
        conn.rollback()
        cur.close()

logging.getLogger('sqlglot').setLevel(logging.ERROR)
