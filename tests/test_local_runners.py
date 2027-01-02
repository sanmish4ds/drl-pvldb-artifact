import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "mac"))
sys.path.insert(0, str(ROOT / "scripts"))

import count_tokens_calibrate as ctc  # noqa: E402
import local_batch_runner as lbr  # noqa: E402


def test_count_tokens_calibrate_local(tmp_path):
    sample = tmp_path / "sample.jsonl"
    out = tmp_path / "out.json"
    sample.write_text(json.dumps({
        "stratum": "suite|B0",
        "custom_id": "q1__B0",
        "o200k_input": 4,
        "params": {"system": "You write SQL.", "messages": [{"role": "user", "content": "How many?"}]},
    }) + "\n")
    ctc.main([str(sample), str(out)])
    rows = json.loads(out.read_text())
    assert rows[0]["custom_id"] == "q1__B0"
    assert rows[0]["local_input"] > 0
    assert "claude_input" not in rows[0]


def test_local_batch_runner_params_and_openai_shapes(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCAL_LLM_URL", "https://local-llm.test")
    monkeypatch.setenv("LOCAL_LLM_TOKEN", "test-token")
    monkeypatch.setenv("LOCAL_LLM_MODEL", "qwen2.5:7b-instruct")
    seen = []

    def fake_complete(messages, max_tokens=1024, temperature=0, seed=7, model=None, timeout_s=None, json_mode=False):
        seen.append({"messages": messages, "max_tokens": max_tokens, "model": model})
        return {"text": "```sql\nSELECT 1\n```", "input_tokens": 5, "output_tokens": 3,
                "stop_reason": "stop", "model": model, "latency_ms": 1.0}

    monkeypatch.setattr(lbr, "complete_chat", fake_complete)
    req = tmp_path / "req.jsonl"
    out = tmp_path / "out.jsonl"
    req.write_text(
        json.dumps({"custom_id": "a__B0", "params": {
            "system": "sys", "messages": [{"role": "user", "content": "q1"}], "max_tokens": 32}}) + "\n"
        + json.dumps({"custom_id": "b__B0", "body": {
            "messages": [{"role": "system", "content": "sys"}, {"role": "user", "content": "q2"}],
            "max_completion_tokens": 48}}) + "\n"
    )
    lbr.run(str(req), str(out))
    rows = [json.loads(x) for x in out.read_text().splitlines()]
    assert [r["custom_id"] for r in rows] == ["a__B0", "b__B0"]
    assert all(r["result"]["type"] == "succeeded" for r in rows)
    assert seen[0]["messages"][0] == {"role": "system", "content": "sys"}
    assert seen[1]["max_tokens"] == 48
    # resume skips succeeded ids
    lbr.run(str(req), str(out))
    assert len(out.read_text().splitlines()) == 2


def test_hosted_batch_verbs_are_rejected(monkeypatch):
    import anthropic_batch_client as abc
    import openai_batch_client as obc
    import pytest
    monkeypatch.setattr(abc.sys, "argv", ["anthropic_batch_client.py", "submit"])
    with pytest.raises(SystemExit):
        abc.main()
    monkeypatch.setattr(obc.sys, "argv", ["openai_batch_client.py", "submit"])
    with pytest.raises(SystemExit):
        obc.main()
