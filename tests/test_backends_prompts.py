import json
import os

import pytest

from drl.backends import AnthropicBatchBackend, FakeBackend, GenRequest, PaidCallBlocked
from drl.prompts import build_prompt


def _req(cid="q1__B2"):
    p = build_prompt("How many orders?", "orders(order_id, total)", "postgres")
    return GenRequest(cid, p["system"], [{"role": "user", "content": p["user"]}], 512, meta={"gold_sql": "SELECT 1"})


def test_prompt_identical_outside_schema_block():
    a = build_prompt("Q?", "a(x)", "postgres")
    b = build_prompt("Q?", "b(y, z)\nc(w)", "postgres")
    assert a["user"] == b["user"]
    assert a["system"].split("Schema:")[0] == b["system"].split("Schema:")[0]


def test_anthropic_params_have_no_sampling_knobs():
    be = AnthropicBatchBackend()
    p = be.params(_req())
    assert p["model"] == "claude-sonnet-5-5"
    assert not {"temperature", "top_p", "top_k"} & set(p)
    assert p["thinking"] == {"type": "between_tools"}
    assert p["output_config"] == {"effort": "low"}


def test_batch_file_and_custom_id_validation(tmp_path):
    be = AnthropicBatchBackend()
    sha = be.write_batch_file([_req("a__B0"), _req("a__B2")], tmp_path / "b.jsonl")
    lines = [json.loads(x) for x in (tmp_path / "b.jsonl").read_text().splitlines()]
    assert [x["custom_id"] for x in lines] == ["a__B0", "a__B2"] and len(sha) == 64
    with pytest.raises(ValueError):
        be.batch_lines([_req("bad id!")])


def test_paid_calls_blocked_without_double_opt_in(monkeypatch):
    monkeypatch.delenv("DRL_ALLOW_PAID", raising=False)
    for be in (AnthropicBatchBackend(), AnthropicBatchBackend(allow_paid=True)):
        with pytest.raises(PaidCallBlocked):
            be.submit([_req()])
    monkeypatch.setenv("DRL_ALLOW_PAID", "1")
    with pytest.raises(PaidCallBlocked):
        AnthropicBatchBackend(allow_paid=False).generate([_req()])


def test_parse_batch_result():
    be = AnthropicBatchBackend()
    ok = be.parse_result({"custom_id": "x", "result": {"type": "succeeded", "message": {
        "content": [{"type": "thinking", "thinking": "..."}, {"type": "text", "text": "```sql\nSELECT 1\n```"}],
        "usage": {"input_tokens": 10, "output_tokens": 5}, "stop_reason": "end_turn"}}})
    assert ok.raw_text == "```sql\nSELECT 1\n```" and ok.input_tokens == 10
    bad = be.parse_result({"custom_id": "y", "result": {"type": "errored", "error": {"type": "invalid_request"}}})
    assert bad.raw_text is None and "invalid_request" in bad.error


def test_fake_backend_default_echo():
    r = FakeBackend().generate([_req()])[0]
    assert r.raw_text == "```sql\nSELECT 1\n```" and r.backend == "fake"
