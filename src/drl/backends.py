"""Pluggable generation backends. Every backend returns raw text exactly as received.

FakeBackend         deterministic, offline (tests / harness validation)
OllamaBackend       local open models via the token-gated LOCAL_LLM_* endpoint
LocalLLMBackend     same local endpoint; sequential stand-in for hosted batch APIs
FrozenBatchParser   parse frozen Message-Batches-shaped JSONL (no network)
ReplayBackend       serve those frozen results by custom_id
"""
from __future__ import annotations

import hashlib
import json
import re
import time
from dataclasses import dataclass, field
from typing import Callable, Iterable

from .local_llm import LocalLLMError, complete_chat, local_llm_model


@dataclass
class GenRequest:
    custom_id: str                 # [A-Za-z0-9_-]{1,64}
    system: str
    messages: list[dict]           # [{"role": "user"|"assistant", "content": str}, ...]
    max_tokens: int = 1024
    meta: dict = field(default_factory=dict)

    def digest(self) -> str:
        return hashlib.sha256(json.dumps([self.system, self.messages, self.max_tokens],
                                         sort_keys=True).encode()).hexdigest()


@dataclass
class GenResponse:
    custom_id: str
    raw_text: str | None
    input_tokens: int | None = None
    output_tokens: int | None = None
    error: str | None = None
    backend: str = ""
    model: str = ""
    latency_ms: float | None = None
    stop_reason: str | None = None


_CID = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


class Backend:
    name = "base"
    model = ""

    def generate(self, reqs: list[GenRequest]) -> list[GenResponse]:
        raise NotImplementedError


class FakeBackend(Backend):
    """policy(req) -> raw text. Default policy echoes meta['gold_sql'] in a fenced block."""
    name = "fake"

    def __init__(self, policy: Callable[[GenRequest], str] | None = None, model: str = "fake-gold"):
        self.policy = policy or (lambda r: f"```sql\n{r.meta['gold_sql']}\n```")
        self.model = model

    def generate(self, reqs):
        out = []
        for r in reqs:
            txt = self.policy(r)
            toks = len((r.system + " ".join(m["content"] for m in r.messages)).split())
            out.append(GenResponse(r.custom_id, txt, input_tokens=toks, output_tokens=len(txt.split()),
                                   backend=self.name, model=self.model, latency_ms=0.0, stop_reason="end_turn"))
        return out


class LocalLLMBackend(Backend):
    """Sequential calls to the token-gated local model. Replaces hosted batch APIs."""
    name = "local-llm"

    def __init__(self, model: str | None = None, seed: int = 7, timeout_s: int = 600):
        self.model = (model or "").strip() or local_llm_model()
        self.seed, self.timeout_s = seed, timeout_s

    def generate(self, reqs):
        out = []
        for r in reqs:
            messages = [{"role": "system", "content": r.system}] + list(r.messages)
            try:
                d = complete_chat(messages, max_tokens=r.max_tokens, temperature=0, seed=self.seed,
                                  model=self.model, timeout_s=self.timeout_s)
                out.append(GenResponse(r.custom_id, d.get("text"),
                                       input_tokens=d.get("input_tokens"), output_tokens=d.get("output_tokens"),
                                       backend=self.name, model=d.get("model") or self.model,
                                       latency_ms=d.get("latency_ms"), stop_reason=d.get("stop_reason")))
            except Exception as e:  # recorded, never silently dropped
                out.append(GenResponse(r.custom_id, None, error=f"{type(e).__name__}: {e}",
                                       backend=self.name, model=self.model))
        return out


class OllamaBackend(LocalLLMBackend):
    """Local open models through LOCAL_LLM_URL (temperature 0, fixed seed)."""
    name = "ollama"

    def __init__(self, model: str | None = None, url: str | None = None, seed: int = 7,
                 num_ctx: int = 32768, timeout_s: int = 600):
        # url/num_ctx kept so older call sites still construct; the gate URL comes from LOCAL_LLM_URL.
        super().__init__(model=model, seed=seed, timeout_s=timeout_s)
        self.url, self.num_ctx = url, num_ctx


class FrozenBatchParser:
    """Build and parse the frozen Message-Batches JSONL shape. No network, no API key."""
    name = "frozen-batch"
    FORBIDDEN_PARAMS = ("temperature", "top_p", "top_k")

    def __init__(self, model: str = "claude-sonnet-5-5", effort: str = "low", max_tokens: int = 1024):
        self.model, self.effort, self.max_tokens = model, effort, max_tokens

    def params(self, r: GenRequest) -> dict:
        p = {"model": self.model, "max_tokens": min(r.max_tokens, self.max_tokens),
             "system": r.system, "messages": r.messages,
             "thinking": {"type": "between_tools"},
             "output_config": {"effort": self.effort}}
        bad = [k for k in self.FORBIDDEN_PARAMS if k in p]
        assert not bad, bad
        return p

    def batch_lines(self, reqs: Iterable[GenRequest]) -> list[dict]:
        lines = []
        for r in reqs:
            if not _CID.match(r.custom_id):
                raise ValueError(f"invalid custom_id {r.custom_id!r}")
            lines.append({"custom_id": r.custom_id, "params": self.params(r)})
        return lines

    def write_batch_file(self, reqs, path) -> str:
        lines = self.batch_lines(reqs)
        with open(path, "w") as f:
            for ln in lines:
                f.write(json.dumps(ln) + "\n")
        return hashlib.sha256(open(path, "rb").read()).hexdigest()

    def parse_result(self, d: dict) -> GenResponse:
        res = d.get("result", {})
        if res.get("type") != "succeeded":
            return GenResponse(d["custom_id"], None, error=json.dumps(res)[:500], backend=self.name, model=self.model)
        msg = res["message"]
        text = "".join(b.get("text", "") for b in msg.get("content", []) if b.get("type") == "text")
        u = msg.get("usage", {})
        return GenResponse(d["custom_id"], text, input_tokens=u.get("input_tokens"),
                           output_tokens=u.get("output_tokens"), backend=self.name, model=self.model,
                           stop_reason=msg.get("stop_reason"))


class ReplayBackend(Backend):
    """Serve frozen Message-Batches-shaped results (raw JSONL files) by custom_id.
    Requests with no stored result are written to `pending_path` and returned as
    error='pending', so a later local run can fill them and the score can be replayed."""
    name = "frozen-batch-replay"

    def __init__(self, result_files, pending_path=None, model="claude-sonnet-5-5", effort="low", max_tokens=1024,
                 id_prefix=""):
        self.model = model
        self.parser = FrozenBatchParser(model=model, effort=effort, max_tokens=max_tokens)
        self.store = {}
        self.id_prefix = id_prefix
        for f in result_files:
            for line in open(f):
                if line.strip():
                    d = json.loads(line)
                    self.store[d["custom_id"]] = d
        self.pending_path = pending_path
        self.pending = []

    def generate(self, reqs):
        out = []
        for r in reqs:
            d = self.store.get(self.id_prefix + r.custom_id)
            if d is None:
                self.pending.append(r)
                out.append(GenResponse(r.custom_id, None, error="pending", backend=self.name, model=self.model))
                continue
            g = self.parser.parse_result(d)
            g.custom_id = r.custom_id
            g.backend = self.name
            out.append(g)
        if self.pending and self.pending_path:
            self.parser.write_batch_file(self.pending, self.pending_path)
        return out


def local_result_line(custom_id: str, text: str | None, *, error: str | None = None,
                      input_tokens=None, output_tokens=None, stop_reason=None,
                      model: str = "", latency_ms: float | None = None) -> dict:
    """Message-Batches-shaped line so ReplayBackend and the scorers stay unchanged."""
    if error or text is None:
        res = {"type": "errored", "error": (error or "empty completion")[:400]}
    else:
        res = {"type": "succeeded", "message": {
            "content": [{"type": "text", "text": text}],
            "usage": {"input_tokens": input_tokens, "output_tokens": output_tokens},
            "stop_reason": stop_reason}}
    rec = {"custom_id": custom_id, "result": res}
    if model or latency_ms is not None:
        rec["local"] = {"model": model, "latency_ms": None if latency_ms is None else round(latency_ms),
                        "finished_at": time.strftime("%Y-%m-%dT%H:%M:%S%z")}
    return rec


# Historical name kept so reconstruction scripts that rebuild frozen request files still import.
AnthropicBatchBackend = FrozenBatchParser
PaidCallBlocked = LocalLLMError
