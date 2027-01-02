import json
from io import BytesIO
from urllib.error import HTTPError

import pytest

from drl.local_llm import (
    LocalLLMError,
    chat_url,
    complete_chat,
    complete_json,
    extract_json_object,
    paid_host,
)


class _Resp:
    def __init__(self, payload):
        self._payload = payload if isinstance(payload, (bytes, bytearray)) else json.dumps(payload).encode()

    def read(self):
        return self._payload

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _cfg(monkeypatch, url="https://local-llm.test"):
    monkeypatch.setenv("LOCAL_LLM_URL", url)
    monkeypatch.setenv("LOCAL_LLM_TOKEN", "test-token")
    monkeypatch.setenv("LOCAL_LLM_MODEL", "qwen2.5:7b-instruct")


def test_chat_url_shapes():
    assert chat_url("https://local-llm.test") == ("https://local-llm.test/v1/chat/completions", False)
    assert chat_url("https://local-llm.test/v1") == ("https://local-llm.test/v1/chat/completions", False)
    assert chat_url("https://local-llm.test/api/chat") == ("https://local-llm.test/api/chat", True)


def test_paid_host_refused(monkeypatch):
    paid = "https://api." + "openai.com"
    _cfg(monkeypatch, url=paid)
    with pytest.raises(LocalLLMError, match="hosted frontier"):
        complete_chat([{"role": "user", "content": "hi"}])
    assert paid_host("https://api." + "anthropic.com/v1")
    assert not paid_host("https://sanjays-mac-mini.tailba1f96.ts.net")


def test_missing_token_raises(monkeypatch):
    monkeypatch.setenv("LOCAL_LLM_URL", "https://local-llm.test")
    monkeypatch.delenv("LOCAL_LLM_TOKEN", raising=False)
    with pytest.raises(LocalLLMError, match="LOCAL_LLM_TOKEN"):
        complete_chat([{"role": "user", "content": "hi"}])


def test_complete_chat_openai_shape(monkeypatch):
    _cfg(monkeypatch)
    captured = {}

    def fake_urlopen(req, timeout=None):
        captured["url"] = req.full_url
        captured["auth"] = req.get_header("Authorization")
        captured["body"] = json.loads(req.data.decode())
        return _Resp({
            "choices": [{"message": {"content": "SELECT 1"}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 3, "completion_tokens": 2},
        })

    monkeypatch.setattr("drl.local_llm.urllib.request.urlopen", fake_urlopen)
    out = complete_chat([{"role": "user", "content": "q"}], max_tokens=16)
    assert out["text"] == "SELECT 1" and out["input_tokens"] == 3
    assert captured["url"].endswith("/v1/chat/completions")
    assert captured["auth"] == "Bearer test-token"
    assert captured["body"]["temperature"] == 0


def test_complete_chat_native_shape(monkeypatch):
    _cfg(monkeypatch, url="https://local-llm.test/api/chat")

    def fake_urlopen(req, timeout=None):
        body = json.loads(req.data.decode())
        assert body["stream"] is False and "options" in body
        return _Resp({"message": {"content": "ok"}, "prompt_eval_count": 2, "eval_count": 1, "done_reason": "stop"})

    monkeypatch.setattr("drl.local_llm.urllib.request.urlopen", fake_urlopen)
    out = complete_chat([{"role": "user", "content": "q"}])
    assert out["text"] == "ok" and out["output_tokens"] == 1


def test_http_error_does_not_include_token(monkeypatch):
    _cfg(monkeypatch)

    def fake_urlopen(req, timeout=None):
        raise HTTPError(req.full_url, 401, "nope", hdrs=None, fp=BytesIO(b"unauthorized"))

    monkeypatch.setattr("drl.local_llm.urllib.request.urlopen", fake_urlopen)
    with pytest.raises(LocalLLMError, match="HTTP 401") as ei:
        complete_chat([{"role": "user", "content": "q"}])
    assert "test-token" not in str(ei.value)


def test_extract_json_object_fenced_and_prose():
    assert extract_json_object('```json\n{"difficulty": "EASY", "tables": []}\n```')["difficulty"] == "EASY"
    assert extract_json_object('note {"difficulty": "HARD", "tables": ["T"]} trailing')["tables"] == ["T"]
    assert extract_json_object("not json") is None


def test_complete_json_retries_until_valid(monkeypatch):
    _cfg(monkeypatch)
    calls = {"n": 0}

    def fake_urlopen(req, timeout=None):
        calls["n"] += 1
        body = json.loads(req.data.decode())
        assert body.get("response_format") == {"type": "json_object"}
        if calls["n"] == 1:
            text = "sorry, not json"
        else:
            text = '{"difficulty": "MEDIUM", "tables": ["ORDERS"], "reasoning": "join"}'
        return _Resp({"choices": [{"message": {"content": text}, "finish_reason": "stop"}]})

    monkeypatch.setattr("drl.local_llm.urllib.request.urlopen", fake_urlopen)

    def _ok(d):
        return d.get("difficulty") in {"EASY", "MEDIUM", "HARD", "NESTED"}

    parsed = complete_json(
        [{"role": "user", "content": "classify"}],
        validate=_ok,
        retries=2,
    )
    assert parsed["difficulty"] == "MEDIUM" and calls["n"] == 2
