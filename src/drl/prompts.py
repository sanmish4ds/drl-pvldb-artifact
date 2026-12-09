"""One prompt template for every setup. Only the schema block changes between setups."""
from __future__ import annotations

TEMPLATE_VERSION = "drl-v20-prompt-1"

DIALECT_RULES = {
    "postgres": (
        "PostgreSQL rules: use LIMIT n (not FETCH FIRST), EXCEPT (not MINUS), COALESCE(x,y) (not NVL), "
        "CASE WHEN (not DECODE), STRING_AGG(col, sep ORDER BY ...) (not LISTAGG), "
        "EXTRACT(YEAR FROM col) for date parts, WITH RECURSIVE for hierarchies (not CONNECT BY)."
    ),
    "mysql": (
        "MySQL rules: use LIMIT n (not FETCH FIRST), COALESCE(x,y) (not NVL), CASE WHEN (not DECODE), "
        "GROUP_CONCAT(col ORDER BY ... SEPARATOR sep) for string aggregation, YEAR(col) for year extraction, "
        "WITH RECURSIVE for hierarchies. NULLS LAST / NULLS FIRST are not supported."
    ),
    "sqlite": (
        "SQLite rules: use LIMIT, COALESCE, CASE WHEN, GROUP_CONCAT, strftime('%Y', col) for years. "
        "Do not use NULLS LAST / NULLS FIRST."
    ),
}
DB_LABEL = {"postgres": "PostgreSQL", "mysql": "MySQL", "sqlite": "SQLite"}


def build_prompt(question: str, schema_block: str, dialect: str = "postgres", evidence: str | None = None) -> dict:
    """Return {'system','user'}; identical text outside `schema_block` for every setup."""
    system = (
        f"You are a {DB_LABEL[dialect]} SQL generator.\n"
        "Return exactly ONE runnable SELECT or WITH ... SELECT statement in a single ```sql fenced block.\n"
        "Use ONLY tables and columns from the schema below. No DDL/DML. No prose.\n"
        "Qualify column names with table aliases in joins.\n"
        f"{DIALECT_RULES[dialect]}\n\n"
        f"Schema:\n{schema_block.strip()}"
    )
    user = question.strip()
    if evidence:
        user += f"\n\nEvidence: {evidence.strip()}"
    user += "\n\nReturn only the SQL statement."
    return {"system": system, "user": user}


def repair_turn(reason: str) -> str:
    return (f"The previous SQL was rejected by the middleware: {reason}\n"
            "Return a corrected single SELECT statement in one ```sql fenced block. No prose.")
