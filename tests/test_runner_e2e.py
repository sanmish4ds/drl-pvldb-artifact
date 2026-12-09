"""End-to-end fake-model runs on the seeded box PG17 / MariaDB suite databases (skip if absent)."""
import json

import pytest

from drl.backends import FakeBackend
from drl.runner import RunConfig, cid, classify_error, run_paired
from drl.suite import connector, load_questions, load_schemas


def _available(dialect):
    try:
        connector(dialect)("SALES_ORDER").close()
        return True
    except Exception:
        return False


def _policy(r):
    g = r.meta["gold_sql"]
    if "repair_round" in r.meta:
        return f"```sql\n{g}\n```"
    n = int(r.meta["qid"].split("-")[-1]) % 4
    if n == 1:
        return "```sql\nSELECT no_such_col FROM (" + g + ") q\n```"   # invalid column -> repaired in B3
    if n == 2:
        return f"```sql\n{g}\n```\n```sql\nSELECT 1\n```"              # two blocks -> unparseable
    return f"```sql\n{g}\n```"


@pytest.mark.parametrize("dialect", ["postgres", "mysql"])
def test_paired_fake_e2e(tmp_path, dialect):
    if not _available(dialect):
        pytest.skip(f"no seeded {dialect} suite DBs")
    qs = [q for q in load_questions(dialect) if q.schema in ("SALES_ORDER", "UNIVERSITY")][:24]
    sch = load_schemas(dialect, connector(dialect))
    s = run_paired(qs, sch, FakeBackend(_policy), connector(dialect), RunConfig(dialect=dialect), tmp_path)
    raw = [json.loads(x) for x in (tmp_path / "raw_responses.jsonl").read_text().splitlines()]
    assert len([r for r in raw if r["round"] == 1]) == 6 * len(qs)       # B3 reuses B2 raw
    assert all(r["raw_text"] is not None and len(r["prompt_sha256"]) == 64 for r in raw)
    for k in ("B0", "B1", "LEX", "B2", "B2NH", "ORACLE", "B3"):
        assert s[k]["n"] == len(qs) and sum(s[k]["outcomes"].values()) == len(qs)
    recs = [json.loads(x) for x in (tmp_path / "records.jsonl").read_text().splitlines()]
    gerr = {r["qid"] for r in recs if r["outcome"] == "gold_error"}   # MariaDB rejects some MySQL-8 golds
    ok = [q for q in qs if q.id not in gerr]
    n_bad = sum(int(q.id.split("-")[-1]) % 4 == 1 for q in ok)
    n_two = sum(int(q.id.split("-")[-1]) % 4 == 2 for q in ok)
    n_two_all = sum(int(q.id.split("-")[-1]) % 4 == 2 for q in qs)
    n_bad_all = sum(int(q.id.split("-")[-1]) % 4 == 1 for q in qs)
    assert s["B2"]["invalid_column"] == n_bad and s["B2"]["outcomes"]["unparseable"] == n_two
    assert s["B3"]["repaired"] == n_bad + n_two and s["B3"]["outcomes"]["delivered_correct"] == len(ok)
    assert s["B3"]["invalid_column_any_attempt"] == n_bad_all and s["B3"]["invalid_column"] == 0
    b3 = [r for r in recs if r["setup"] == "B3"]
    assert len([r for r in raw if r["round"] == 2]) == sum(r["n_repairs"] > 0 for r in b3) >= n_bad + n_two


def test_custom_id_and_error_classes():
    assert cid("t1a-001", "B3", 1) == "t1a-001__B3__r1"
    assert classify_error('UndefinedColumn: column "x" does not exist')["invalid_column"]
    assert classify_error("(1054, \"Unknown column 'x' in 'field list'\")")["invalid_column"]
    assert classify_error('UndefinedTable: relation "t" does not exist')["invalid_table"]
