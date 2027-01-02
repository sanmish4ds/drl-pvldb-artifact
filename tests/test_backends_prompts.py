import json

import pytest

from drl.backends import FakeBackend, FrozenBatchParser, GenRequest, LocalLLMBackend
from drl.prompts import build_prompt


def _req(cid="q1__B2"):
    p = build_prompt("How many orders?", "orders(order_id, total)", "postgres")
    return GenRequest(cid, p["system"], [{"role": "user", "content": p["user"]}], 512, meta={"gold_sql": "SELECT 1"})


def test_prompt_identical_outside_schema_block():
    a = build_prompt("Q?", "a(x)", "postgres")
    b = build_prompt("Q?", "b(y, z)\nc(w)", "postgres")
    assert a["user"] == b["user"]
    assert a["system"].split("Schema:")[0] == b["system"].split("Schema:")[0]


def test_frozen_params_have_no_sampling_knobs():
    be = FrozenBatchParser()
    p = be.params(_req())
    assert p["model"] == "claude-sonnet-5-5"
    assert not {"temperature", "top_p", "top_k"} & set(p)
    assert p["thinking"] == {"type": "between_tools"}
    assert p["output_config"] == {"effort": "low"}


def test_batch_file_and_custom_id_validation(tmp_path):
    be = FrozenBatchParser()
    sha = be.write_batch_file([_req("a__B0"), _req("a__B2")], tmp_path / "b.jsonl")
    lines = [json.loads(x) for x in (tmp_path / "b.jsonl").read_text().splitlines()]
    assert [x["custom_id"] for x in lines] == ["a__B0", "a__B2"] and len(sha) == 64
    with pytest.raises(ValueError):
        be.batch_lines([_req("bad id!")])


def test_parse_batch_result():
    be = FrozenBatchParser()
    ok = be.parse_result({"custom_id": "x", "result": {"type": "succeeded", "message": {
        "content": [{"type": "thinking", "thinking": "..."}, {"type": "text", "text": "```sql\nSELECT 1\n```"}],
        "usage": {"input_tokens": 10, "output_tokens": 5}, "stop_reason": "end_turn"}}})
    assert ok.raw_text == "```sql\nSELECT 1\n```" and ok.input_tokens == 10
    bad = be.parse_result({"custom_id": "y", "result": {"type": "errored", "error": {"type": "invalid_request"}}})
    assert bad.raw_text is None and "invalid_request" in bad.error


def test_fake_backend_default_echo():
    r = FakeBackend().generate([_req()])[0]
    assert r.raw_text == "```sql\nSELECT 1\n```" and r.backend == "fake"


def test_local_backend_uses_mocked_gate(monkeypatch):
    monkeypatch.setenv("LOCAL_LLM_URL", "https://local-llm.test")
    monkeypatch.setenv("LOCAL_LLM_TOKEN", "test-token")
    monkeypatch.setenv("LOCAL_LLM_MODEL", "qwen2.5:7b-instruct")
    captured = {}

    class _Resp:
        def read(self):
            return json.dumps({
                "choices": [{"message": {"content": "```sql\nSELECT 1\n```"}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 11, "completion_tokens": 4},
            }).encode()

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def fake_urlopen(req, timeout=None):
        captured["url"] = req.full_url
        captured["auth"] = req.headers.get("Authorization")
        captured["body"] = json.loads(req.data.decode())
        return _Resp()

    monkeypatch.setattr("drl.local_llm.urllib.request.urlopen", fake_urlopen)
    out = LocalLLMBackend().generate([_req()])[0]
    assert out.raw_text == "```sql\nSELECT 1\n```"
    assert out.input_tokens == 11 and out.backend == "local-llm"
    assert captured["url"] == "https://local-llm.test/v1/chat/completions"
    assert captured["auth"] == "Bearer test-token"
    assert captured["body"]["model"] == "qwen2.5:7b-instruct"
    assert captured["body"]["messages"][0]["role"] == "system"
