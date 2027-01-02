import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _load(rel):
    path = ROOT / rel
    spec = importlib.util.spec_from_file_location(rel.replace("/", "_"), path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_legacy_client_calls_local_gate(monkeypatch):
    monkeypatch.setenv("LOCAL_LLM_URL", "https://local-llm.test")
    monkeypatch.setenv("LOCAL_LLM_TOKEN", "test-token")
    monkeypatch.setenv("LOCAL_LLM_MODEL", "qwen2.5:7b-instruct")
    mod = _load("legacy/esq_llm_client.py")
    captured = {}

    def fake_complete(messages, max_tokens=1024, temperature=0, seed=7, model=None, timeout_s=None, json_mode=False):
        captured["messages"] = messages
        captured["model"] = model
        return {"text": "SELECT 1", "input_tokens": 1, "output_tokens": 1, "stop_reason": "stop",
                "model": model, "latency_ms": 1}

    monkeypatch.setattr(mod, "complete_chat", fake_complete)
    client = mod.DirectLLMClient("openai", "gpt-4o", {"SALES_ORDER": "orders(id)"}, dialect="postgres")
    sql, err, meta = client.generate_sql("How many orders?", "SALES_ORDER")
    assert err is None and sql == "SELECT 1"
    assert captured["model"] == "qwen2.5:7b-instruct"
    assert captured["messages"][0]["role"] == "system"


def test_import_client_din_sql_json_retry(monkeypatch):
    monkeypatch.setenv("LOCAL_LLM_URL", "https://local-llm.test")
    monkeypatch.setenv("LOCAL_LLM_TOKEN", "test-token")
    mod = _load("_import/experiments/esq_llm_client.py")
    calls = {"n": 0}

    def fake_complete_json(messages, validate=None, retries=2, max_tokens=512, model=None):
        calls["n"] += 1
        payload = {"difficulty": "HARD", "tables": ["ORDERS"], "reasoning": "join"}
        assert validate is None or validate(payload)
        return payload

    monkeypatch.setattr(mod, "complete_json", fake_complete_json)
    client = mod.DirectLLMClient("google", "gemini", {"SALES_ORDER": "orders(id)"})
    info = client._din_sql_classify("orders per customer", "orders(id)")
    assert info["difficulty"] == "HARD" and calls["n"] == 1
