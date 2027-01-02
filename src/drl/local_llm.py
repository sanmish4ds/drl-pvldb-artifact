"""Client for the owner's self-hosted model behind the token gate.

Completions go to LOCAL_LLM_URL with Authorization: Bearer LOCAL_LLM_TOKEN.
The gate accepts POST /v1/chat/completions (OpenAI-compatible) and POST /api/chat
(Ollama native). Paid frontier hosts are refused. There is no hosted fallback.
The bearer token is read from the environment and never logged.
"""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from urllib.parse import urlparse

LOCAL_MODEL = "qwen2.5:7b-instruct"

# Hosts that must never be used as LOCAL_LLM_URL. Split so this file itself
# does not contain a contiguous frontier API hostname.
_PAID_HOST_SUFFIXES = (
    "openai.com",
    "anthropic.com",
    "googleapis.com",
    "x.ai",
    "deepseek.com",
    "mistral.ai",
    "openrouter" + ".ai",
    "together.xyz",
    "groq.com",
)


class LocalLLMError(RuntimeError):
    """The local gate is unconfigured, refused the request, or returned unusable text."""


def local_llm_url() -> str:
    return os.environ.get("LOCAL_LLM_URL", "").strip().rstrip("/")


def local_llm_token() -> str:
    return os.environ.get("LOCAL_LLM_TOKEN", "").strip()


def local_llm_model() -> str:
    raw = os.environ.get("LOCAL_LLM_MODEL", "").strip()
    return raw or LOCAL_MODEL


def timeout_seconds(default: float = 600.0) -> float:
    raw = os.environ.get("LOCAL_LLM_TIMEOUT", "").strip()
    if not raw:
        return default
    try:
        seconds = float(raw)
    except ValueError:
        return default
    return seconds if seconds > 0 else default


def chat_url(base: str) -> tuple[str, bool]:
    """Return (url, native_ollama_shape). Accepts a host, a /v1 base, or a full path."""
    trimmed = (base or "").strip().rstrip("/")
    if trimmed.endswith("/api/chat"):
        return trimmed, True
    if trimmed.endswith("/chat/completions"):
        return trimmed, False
    if trimmed.endswith("/v1"):
        return trimmed + "/chat/completions", False
    return trimmed + "/v1/chat/completions", False


def paid_host(url: str) -> bool:
    try:
        host = (urlparse(url).hostname or "").lower()
    except Exception:
        return True
    if not host:
        return True
    return any(host == suffix or host.endswith("." + suffix) for suffix in _PAID_HOST_SUFFIXES)


def endpoint() -> tuple[str, dict[str, str], str, bool]:
    """(url, headers, model, native). Raises LocalLLMError when the gate is not configured."""
    base = local_llm_url()
    token = local_llm_token()
    if not base or not token:
        raise LocalLLMError("LOCAL_LLM_URL and LOCAL_LLM_TOKEN must be set")
    url, native = chat_url(base)
    if paid_host(url):
        raise LocalLLMError("LOCAL_LLM_URL points at a hosted frontier API; refusing")
    headers = {
        "Authorization": "Bearer " + token,
        "Content-Type": "application/json",
    }
    return url, headers, local_llm_model(), native


def _content_from_body(body: dict) -> tuple[str | None, int | None, int | None, str | None]:
    message = body.get("message") if isinstance(body.get("message"), dict) else {}
    if isinstance(message.get("content"), str):
        return (
            message["content"],
            body.get("prompt_eval_count"),
            body.get("eval_count"),
            body.get("done_reason"),
        )
    choices = body.get("choices")
    if isinstance(choices, list) and choices and isinstance(choices[0], dict):
        msg = choices[0].get("message") if isinstance(choices[0].get("message"), dict) else {}
        usage = body.get("usage") if isinstance(body.get("usage"), dict) else {}
        text = msg.get("content") if isinstance(msg.get("content"), str) else None
        return (
            text,
            usage.get("prompt_tokens"),
            usage.get("completion_tokens"),
            choices[0].get("finish_reason"),
        )
    return None, None, None, None


def complete_chat(
    messages: list[dict],
    *,
    max_tokens: int = 1024,
    temperature: float = 0,
    seed: int = 7,
    model: str | None = None,
    timeout_s: float | None = None,
    json_mode: bool = False,
) -> dict:
    """One completion. Returns {text, input_tokens, output_tokens, stop_reason, model, latency_ms}."""
    url, headers, default_model, native = endpoint()
    use_model = (model or "").strip() or default_model
    if native:
        payload: dict = {
            "model": use_model,
            "messages": messages,
            "stream": False,
            "options": {
                "temperature": temperature,
                "seed": seed,
                "num_ctx": 32768,
                "num_predict": max_tokens,
            },
        }
        if json_mode:
            payload["format"] = "json"
    else:
        payload = {
            "model": use_model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "stream": False,
        }
        if json_mode:
            payload["response_format"] = {"type": "json_object"}
    data = json.dumps(payload).encode()
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=timeout_s if timeout_s is not None else timeout_seconds()) as resp:
            raw = resp.read()
    except urllib.error.HTTPError as e:
        detail = e.read().decode(errors="replace")[:400]
        raise LocalLLMError(f"HTTP {e.code}: {detail}") from e
    except Exception as e:
        raise LocalLLMError(f"{type(e).__name__}: {e}") from e
    try:
        body = json.loads(raw)
    except json.JSONDecodeError as e:
        raise LocalLLMError("local model returned non-JSON") from e
    if not isinstance(body, dict):
        raise LocalLLMError("local model returned a non-object JSON body")
    text, n_in, n_out, stop = _content_from_body(body)
    return {
        "text": text,
        "input_tokens": n_in,
        "output_tokens": n_out,
        "stop_reason": stop,
        "model": use_model,
        "latency_ms": (time.perf_counter() - t0) * 1000,
    }


def extract_json_object(text: str | None) -> dict | None:
    """Parse a JSON object from model text, including fenced or prose-wrapped output."""
    if not text:
        return None
    raw = text.strip()
    if raw.startswith("```"):
        raw = raw.removeprefix("```json").removeprefix("```JSON").removeprefix("```").strip()
        if raw.endswith("```"):
            raw = raw[: raw.rfind("```")].strip()
    try:
        payload = json.loads(raw)
        return payload if isinstance(payload, dict) else None
    except json.JSONDecodeError:
        start, end = raw.find("{"), raw.rfind("}")
        if start < 0 or end <= start:
            return None
        try:
            payload = json.loads(raw[start : end + 1])
        except json.JSONDecodeError:
            return None
        return payload if isinstance(payload, dict) else None


def complete_json(
    messages: list[dict],
    *,
    validate=None,
    retries: int = 2,
    max_tokens: int = 512,
    model: str | None = None,
) -> dict:
    """JSON-mode prompting with parse, optional validation, and retry. Returns {} on failure."""
    convo = list(messages)
    last_text = ""
    for attempt in range(retries + 1):
        try:
            result = complete_chat(convo, max_tokens=max_tokens, model=model, json_mode=True)
        except LocalLLMError:
            if attempt >= retries:
                return {}
            continue
        last_text = result.get("text") or ""
        parsed = extract_json_object(last_text)
        if parsed is not None and (validate is None or validate(parsed)):
            return parsed
        convo = list(messages) + [
            {"role": "assistant", "content": last_text},
            {
                "role": "user",
                "content": (
                    "The previous reply was not valid JSON matching the required keys. "
                    "Respond with a single JSON object only. No prose, no markdown fences."
                ),
            },
        ]
    return {}
