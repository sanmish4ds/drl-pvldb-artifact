"""Direct LLM SQL generation for ESQ-Bench baselines (OpenAI, Anthropic, Ollama).

``dialect`` controls which syntax rules are injected into the system prompt:
  "oracle"   — ESQ-Bench default; injects FETCH FIRST / NVL / MINUS / CONNECT BY rules
  "standard" — No dialect rules; compatible with SQLite and used by the Spider/BIRD
               harness-calibration script (run_spider_bird_harness.py) so that the same
               DirectLLMClient can be used for both ESQ-Bench and published benchmarks
               without inflating or deflating accuracy via dialect-specific hints.
"""
from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path

import requests

_DEMO_PATH = Path(__file__).resolve().parents[1] / "schemas" / "questions" / "few_shot_demos.json"
_DAIL_POOL_PATH = Path(__file__).resolve().parents[1] / "schemas" / "questions" / "dail_sql_demo_pool.json"


def _token_set(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9_]+", text.lower()))


def select_dail_demos(question: str, schema_owner: str, exclude_id: str | None = None, k: int = 3) -> str:
    """DAIL-SQL-style: pick top-k same-schema demos by lexical similarity."""
    if not _DAIL_POOL_PATH.exists():
        return load_few_shot_block()
    pool = json.loads(_DAIL_POOL_PATH.read_text(encoding="utf-8")).get("schemas", {})
    candidates = [d for d in pool.get(schema_owner, []) if d.get("id") != exclude_id]
    if not candidates:
        return load_few_shot_block()
    qtok = _token_set(question)
    scored = sorted(
        candidates,
        key=lambda d: len(qtok & _token_set(d["question"])) / max(len(qtok | _token_set(d["question"])), 1),
        reverse=True,
    )
    lines = ["Example question-SQL pairs (same database, DAIL-SQL-style selection):"]
    for i, d in enumerate(scored[:k], 1):
        ev = d.get("category", "")
        if ev:
            lines.append(f"Example {i} [Evidence: {ev} category]")
        else:
            lines.append(f"Example {i}:")
        lines.append(f"Question: {d['question']}")
        lines.append(f"SQL: {d['sql']}")
    return "\n".join(lines)


def load_few_shot_block() -> str:
    """Return formatted Q→SQL demonstrations for few-shot prompting."""
    if not _DEMO_PATH.exists():
        return ""
    payload = json.loads(_DEMO_PATH.read_text(encoding="utf-8"))
    lines = ["Example question-SQL pairs (follow this style):"]
    for i, d in enumerate(payload.get("demos", []), 1):
        lines.append(f"Example {i} [{d.get('schema', '')}]:")
        lines.append(f"Question: {d['question']}")
        lines.append(f"SQL: {d['sql']}")
    return "\n".join(lines)

ORACLE_RULES = (
    "Oracle rules: use FETCH FIRST n ROWS ONLY (not LIMIT), NVL/NVL2, MINUS (not EXCEPT), "
    "CONNECT BY where needed, NULLS LAST in ORDER BY when relevant."
)

POSTGRES_RULES = (
    "PostgreSQL rules: use LIMIT n (not FETCH FIRST), EXCEPT (not MINUS), "
    "COALESCE(x,y) (not NVL), CASE WHEN (not DECODE), "
    "STRING_AGG(col, sep ORDER BY ...) (not LISTAGG), "
    "EXTRACT(YEAR FROM col) for date parts, WITH RECURSIVE for hierarchies (not CONNECT BY). "
    "NULLS LAST / NULLS FIRST in ORDER BY are valid PostgreSQL syntax."
)

SQLITE_RULES = (
    "SQLite rules: use LIMIT (not FETCH FIRST), EXCEPT (not MINUS), COALESCE (not NVL), "
    "CASE WHEN (not DECODE), GROUP_CONCAT (not LISTAGG/STRING_AGG), "
    "strftime('%Y', col) for year extraction (not EXTRACT), DATE(col) for date truncation. "
    "Do NOT use NULLS LAST / NULLS FIRST in ORDER BY — omit them. "
    "Recursive hierarchies use WITH RECURSIVE, not CONNECT BY."
)

MYSQL_RULES = (
    "MySQL rules: use LIMIT n (not FETCH FIRST), EXCEPT (not MINUS, requires MySQL 8.0.31+), "
    "COALESCE(x,y) (not NVL), CASE WHEN (not DECODE), "
    "GROUP_CONCAT(col ORDER BY ... SEPARATOR sep) for string aggregation (not LISTAGG/STRING_AGG), "
    "YEAR(col) or EXTRACT(YEAR FROM col) for year extraction, WITH RECURSIVE for hierarchies (not CONNECT BY). "
    "Backtick-quote reserved-word identifiers. NULLS LAST / NULLS FIRST are NOT supported — use IS NULL sorting if needed."
)

DRL_COMPILER_RULES = (
    "MANDATORY DRL COMPILER RULES:\n"
    "1. SELECT or WITH...SELECT only. No DDL/DML. Single statement.\n"
    "2. PROJECT exactly the columns the question requests; omit surrogate keys (*_id) unless explicitly asked.\n"
    "3. NULL safety: wrap nullable aggregates as COALESCE(col,0) or COALESCE(col,'') where needed.\n"
    "4. Ordering: if ORDER BY ... DESC, append NULLS LAST unless the question specifies NULLS FIRST.\n"
    "5. Pagination: use LIMIT n (PostgreSQL/MySQL).\n"
    "6. Joins: use only tables/columns listed in the schema below.\n"
    "7. Filters: do not add status/is_active predicates unless the question mentions active/inactive semantics.\n"
    "8. Use bare table names only — never prefix tables with schema names (e.g. portfolios, not PORTFOLIO_MGMT.portfolios).\n"
    "9. Return only the SQL statement — no prose or markdown fences."
)

# DIN-SQL decomposition hints keyed by difficulty classification.
_DIN_SQL_TEMPLATES: dict[str, str] = {
    "EASY": (
        "This is a simple query (single table, basic filter/aggregation). "
        "Generate a direct, concise SELECT statement."
    ),
    "MEDIUM": (
        "This query requires joins or GROUP BY/HAVING aggregation. "
        "First identify the join keys, then build the aggregation clause."
    ),
    "HARD": (
        "This query requires subqueries or complex multi-table joins. "
        "Step 1 — identify the primary driving table. "
        "Step 2 — write any required subqueries. "
        "Step 3 — compose the final SELECT."
    ),
    "NESTED": (
        "This is a nested-complex query. Use divide-and-conquer: "
        "write inner sub-queries or CTEs first, then build the outer query around them. "
        "Window functions or recursive CTEs may be required."
    ),
}


def extract_sql(text: str) -> str | None:
    if not text:
        return None
    m = re.search(r"```(?:sql)?\s*(.*?)```", text, re.I | re.S)
    raw = m.group(1).strip() if m else None
    if not raw:
        # Prefer the first SELECT/WITH line; ignore leading prose.
        m2 = re.search(r"(?is)\b((?:WITH|SELECT)\b.+)", text.strip())
        if not m2:
            return None
        raw = m2.group(1).strip()
    if not re.search(r"\b(SELECT|WITH)\b", raw, re.I):
        return None
    # Keep first statement only (Claude often emits multiple SELECT blocks).
    parts = re.split(r";\s*(?=SELECT|WITH\b)", raw, maxsplit=1, flags=re.I)
    sql = parts[0].strip().rstrip(";")
    # Strip schema qualifiers models hallucinate (e.g. portfolio_mgmt.table).
    # Only strip known schema/owner prefixes -- NOT table aliases (c.customer_id,
    # o.order_id, etc.), which are legitimate and required to disambiguate joins.
    _SCHEMA_OWNERS = (
        "sales_order", "university", "portfolio_mgmt", "healthcare",
        "core_banking", "insurance",
    )
    sql = re.sub(
        rf"\b(?:{'|'.join(_SCHEMA_OWNERS)})\.([a-z][a-z0-9_]*)",
        r"\1", sql, flags=re.I,
    )
    return sql if sql else None


def build_messages(
    question: str,
    schema_context: str | None,
    dialect: str = "oracle",
    few_shot_block: str | None = None,
    middleware_rules: str | None = None,
) -> list[dict]:
    """Build chat messages for SQL generation.

    Parameters
    ----------
    question:       Natural-language question.
    schema_context: Schema hint string (None → zero-shot).
    dialect:        "oracle" (default) injects Oracle syntax rules;
                    "standard" generates plain SQLite-compatible SQL
                    for use in harness-calibration runs against Spider/BIRD.
    """
    ctx = (schema_context or "").strip()
    d = dialect.lower()
    use_oracle = d == "oracle"
    use_sqlite = d == "sqlite"
    use_postgres = d == "postgres"
    demo = (few_shot_block or "").strip()
    demo_block = f"{demo}\n\n" if demo else ""

    use_mysql = d == "mysql"

    if use_oracle:
        dialect_rules = f"{ORACLE_RULES}\n\n"
        db_label = "Oracle SQL"
    elif use_sqlite:
        dialect_rules = f"{SQLITE_RULES}\n\n"
        db_label = "SQLite SQL"
    elif use_postgres:
        dialect_rules = f"{POSTGRES_RULES}\n\n"
        db_label = "PostgreSQL SQL"
    elif use_mysql:
        dialect_rules = f"{MYSQL_RULES}\n\n"
        db_label = "MySQL SQL"
    else:
        dialect_rules = ""
        db_label = "SQL"

    if ctx:
        extra_rules = f"{middleware_rules}\n\n" if middleware_rules else ""
        system = (
            f"You are a {db_label} generator for Workload Verification Suite evaluation.\n"
            f"Return exactly ONE runnable SELECT or WITH … SELECT statement.\n"
            "Use ONLY tables and columns from the schema below. No DDL/DML. No prose.\n"
            "In JOINs, always qualify column names with their table alias "
            "(e.g. c.customer_id = o.customer_id), even if the column name is unique — "
            "never write bare column names like 'ON customer_id = customer_id'.\n"
            f"{dialect_rules}"
            f"{extra_rules}"
            f"{demo_block}"
            f"Schema:\n{ctx}"
        )
        user = question + "\n\nReturn only the SQL statement."
    else:
        zero_shot_hint = (
            ORACLE_RULES if use_oracle else
            SQLITE_RULES if use_sqlite else
            "Use standard SQL compatible with SQLite."
        )
        schema_note = "No schema metadata is provided — infer table/column names from the question.\n"
        system = (
            f"You are a {db_label} generator.\n"
            f"Return exactly ONE runnable SELECT or WITH … SELECT statement.\n"
            f"{schema_note}"
            "No DDL/DML. No prose.\n"
            f"{zero_shot_hint}\n"
            f"{demo_block}"
        )
        user = question + "\n\nReturn only the SQL statement."
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]


class DirectLLMClient:
    def __init__(
        self,
        provider: str,
        model: str,
        schema_hints: dict,
        dialect: str = "oracle",
        question_id: str | None = None,
    ):
        self.provider = provider.lower()
        self.model = model
        self.schema_hints = schema_hints
        self.dialect = dialect
        self.question_id = question_id

    def _din_sql_classify(self, question: str, schema_context: str) -> dict:
        """DIN-SQL Step 1: classify query difficulty and identify relevant tables."""
        prompt = (
            "Classify this natural-language question for SQL generation.\n\n"
            f"Schema:\n{schema_context}\n\n"
            f"Question: {question}\n\n"
            "Respond with a JSON object (keys: difficulty, tables, reasoning).\n"
            'difficulty must be one of: EASY, MEDIUM, HARD, NESTED\n'
            'Example: {"difficulty": "HARD", "tables": ["ORDERS", "PRODUCTS"], '
            '"reasoning": "requires correlated subquery over two tables"}'
        )
        messages = [
            {"role": "system", "content": "You are a SQL query classifier. Respond with valid JSON only. No prose."},
            {"role": "user", "content": prompt},
        ]
        try:
            if self.provider == "openai":
                resp, _ = self._openai(messages)
            elif self.provider == "anthropic":
                resp, _ = self._anthropic(messages)
            elif self.provider == "google":
                resp, _ = self._gemini(messages)
            else:
                return {}
            if resp:
                m = re.search(r"\{.*\}", resp, re.DOTALL)
                if m:
                    return json.loads(m.group())
        except Exception:
            pass
        return {}

    def _din_sql_hint(self, info: dict) -> str:
        """Convert DIN-SQL classification dict into a few-shot-block-style hint."""
        difficulty = info.get("difficulty", "MEDIUM").upper()
        if difficulty not in _DIN_SQL_TEMPLATES:
            difficulty = "MEDIUM"
        tables = info.get("tables", [])
        reasoning = info.get("reasoning", "")
        parts = [f"[DIN-SQL] Difficulty: {difficulty}"]
        if tables:
            parts.append(f"Relevant tables: {', '.join(tables)}")
        if reasoning:
            parts.append(f"Note: {reasoning}")
        parts.append(_DIN_SQL_TEMPLATES[difficulty])
        return "\n".join(parts)

    def generate_sql(
        self, question: str, schema_owner: str, prompt_condition: str = "schema_linked"
    ) -> tuple[str | None, str | None, dict]:
        ctx = ""
        few_shot = None
        middleware_rules = None
        meta: dict = {"prompt_condition": prompt_condition}

        if prompt_condition == "schema_linked":
            ctx = self.schema_hints.get(schema_owner, "")
        elif prompt_condition in ("drl_b1", "drl_b2", "drl_b3"):
            from drl_context import middleware_schema_context

            ctx, meta = middleware_schema_context(
                prompt_condition, question, schema_owner, self.schema_hints
            )
            meta["prompt_condition"] = prompt_condition
            if prompt_condition == "drl_b3":
                middleware_rules = DRL_COMPILER_RULES
        elif prompt_condition == "few_shot":
            ctx = self.schema_hints.get(schema_owner, "")
            few_shot = load_few_shot_block()
        elif prompt_condition == "dail_sql":
            ctx = self.schema_hints.get(schema_owner, "")
            few_shot = select_dail_demos(question, schema_owner, exclude_id=self.question_id, k=3)
        elif prompt_condition == "din_sql":
            ctx = self.schema_hints.get(schema_owner, "")
            info = self._din_sql_classify(question, ctx)
            few_shot = self._din_sql_hint(info)

        meta["context_bytes"] = len(ctx.encode("utf-8")) if ctx else 0
        messages = build_messages(
            question, ctx or None, dialect=self.dialect,
            few_shot_block=few_shot, middleware_rules=middleware_rules,
        )
        try:
            if self.provider == "openai":
                sql, err = self._openai(messages)
            elif self.provider == "anthropic":
                sql, err = self._anthropic(messages)
            elif self.provider == "ollama":
                sql, err = self._ollama(messages)
            elif self.provider == "google":
                sql, err = self._gemini(messages)
            else:
                return None, f"Unknown provider: {self.provider}", meta
            return sql, err, meta
        except Exception as exc:
            return None, str(exc), meta

    def _openai(self, messages: list[dict]) -> tuple[str | None, str | None]:
        key = os.getenv("OPENAI_API_KEY") or os.getenv("LLM_API_KEY")
        if not key:
            return None, "OPENAI_API_KEY / LLM_API_KEY not set"
        url = os.getenv("OPENAI_API_URL", "https://api.openai.com/v1/chat/completions")
        delay = 5.0
        for attempt in range(8):
            r = requests.post(
                url,
                headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
                json={"model": self.model, "messages": messages, "temperature": 0},
                timeout=120,
            )
            if r.status_code == 200:
                content = r.json()["choices"][0]["message"]["content"]
                sql = extract_sql(content)
                return sql, None if sql else "No SQL extracted"
            err = r.text[:300]
            if r.status_code in (429, 503) or "rate" in err.lower():
                if attempt < 7:
                    time.sleep(delay)
                    delay = min(delay * 2, 90)
                    continue
            return None, err
        return None, "Rate limited (max retries exceeded)"

    def _anthropic(self, messages: list[dict]) -> tuple[str | None, str | None]:
        key = os.getenv("ANTHROPIC_API_KEY")
        if not key:
            return None, "ANTHROPIC_API_KEY not set"
        system = messages[0]["content"]
        user = messages[1]["content"]
        r = requests.post(
            "https://api.anthropic.com/v1/messages",
            headers={
                "x-api-key": key,
                "anthropic-version": "2023-06-01",
                "Content-Type": "application/json",
            },
            json={
                "model": self.model,
                "max_tokens": 2048,
                "temperature": 0,
                "system": system,
                "messages": [{"role": "user", "content": user}],
            },
            timeout=120,
        )
        if r.status_code != 200:
            return None, r.text[:300]
        content = r.json()["content"][0]["text"]
        sql = extract_sql(content)
        return sql, None if sql else "No SQL extracted"

    def _ollama(self, messages: list[dict]) -> tuple[str | None, str | None]:
        base = os.getenv("OLLAMA_URL", "http://localhost:11434")
        prompt = messages[0]["content"] + "\n\n" + messages[1]["content"]
        r = requests.post(
            f"{base}/api/generate",
            json={"model": self.model, "prompt": prompt, "stream": False, "options": {"temperature": 0}},
            timeout=180,
        )
        if r.status_code != 200:
            return None, r.text[:300]
        content = r.json().get("response", "")
        sql = extract_sql(content)
        return sql, None if sql else "No SQL extracted"

    def _gemini(self, messages: list[dict]) -> tuple[str | None, str | None]:
        """Google Gemini via generativelanguage REST API (AI Studio key)."""
        key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
        if not key:
            return None, "GEMINI_API_KEY / GOOGLE_API_KEY not set"
        system_text = messages[0]["content"]
        user_text = messages[1]["content"]
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{self.model}:generateContent?key={key}"
        )
        body = {
            "system_instruction": {"parts": [{"text": system_text}]},
            "contents": [{"role": "user", "parts": [{"text": user_text}]}],
            "generationConfig": {"temperature": 0, "maxOutputTokens": 2048},
        }
        delay = 5.0
        for attempt in range(8):
            r = requests.post(url, json=body, timeout=120)
            if r.status_code == 200:
                try:
                    content = r.json()["candidates"][0]["content"]["parts"][0]["text"]
                    sql = extract_sql(content)
                    return sql, None if sql else "No SQL extracted"
                except (KeyError, IndexError) as exc:
                    return None, f"Gemini parse error: {exc} — {r.text[:200]}"
            err = r.text[:300]
            if r.status_code in (429, 503) or "quota" in err.lower() or "rate" in err.lower():
                if attempt < 7:
                    time.sleep(delay)
                    delay = min(delay * 2, 90)
                    continue
            return None, f"Gemini HTTP {r.status_code}: {err}"
        return None, "Gemini rate limited (max retries exceeded)"
