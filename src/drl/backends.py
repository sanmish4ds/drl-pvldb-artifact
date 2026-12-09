"""Pluggable generation backends. Every backend returns raw text exactly as received.

FakeBackend            deterministic, offline (tests / harness validation)
OllamaBackend          local open models (temperature 0, fixed seed)
AnthropicBatchBackend  Message Batches API for claude-sonnet-5-5. BUILT, NOT EXECUTED:
                       network submission requires allow_paid=True AND env DRL_ALLOW_PAID=1.
                       Sends no temperature/top_p/top_k (rejected by claude-sonnet-5-5).
                       The API key is read from the environment at call time and never logged.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import time
import urllib.request
from dataclasses import dataclass, field
from typing import Callable, Iterable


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


class OllamaBackend(Backend):
    name = "ollama"

    def __init__(self, model: str, url: str = "http://localhost:11434", seed: int = 7,
                 num_ctx: int = 16384, timeout_s: int = 600):
        self.model, self.url, self.seed, self.num_ctx, self.timeout_s = model, url, seed, num_ctx, timeout_s

    def generate(self, reqs):
        out = []
        for r in reqs:
            body = {"model": self.model, "stream": False,
                    "messages": [{"role": "system", "content": r.system}] + r.messages,
                    "options": {"temperature": 0, "seed": self.seed, "num_ctx": self.num_ctx,
                                "num_predict": r.max_tokens}}
            t0 = time.perf_counter()
            try:
                req = urllib.request.Request(f"{self.url}/api/chat", data=json.dumps(body).encode(),
                                             headers={"content-type": "application/json"})
                with urllib.request.urlopen(req, timeout=self.timeout_s) as resp:
                    d = json.loads(resp.read())
                out.append(GenResponse(r.custom_id, d.get("message", {}).get("content"),
                                       input_tokens=d.get("prompt_eval_count"), output_tokens=d.get("eval_count"),
                                       backend=self.name, model=self.model,
                                       latency_ms=(time.perf_counter() - t0) * 1000, stop_reason=d.get("done_reason")))
            except Exception as e:  # recorded, never silently dropped
                out.append(GenResponse(r.custom_id, None, error=f"{type(e).__name__}: {e}",
                                       backend=self.name, model=self.model))
        return out


class PaidCallBlocked(RuntimeError):
    pass


class AnthropicBatchBackend(Backend):
    name = "anthropic-batch"
    API = "https://api.anthropic.com/v1"
    FORBIDDEN_PARAMS = ("temperature", "top_p", "top_k")

    def __init__(self, model: str = "claude-sonnet-5-5", effort: str = "low", max_tokens: int = 1024,
                 anthropic_version: str = "2023-06-01", allow_paid: bool = False, poll_s: int = 60):
        self.model, self.effort, self.max_tokens = model, effort, max_tokens
        self.version, self.allow_paid, self.poll_s = anthropic_version, allow_paid, poll_s

    # ---- pure (no network) -------------------------------------------------
    def params(self, r: GenRequest) -> dict:
        p = {"model": self.model, "max_tokens": min(r.max_tokens, self.max_tokens),
             "system": r.system, "messages": r.messages,
             # claude-sonnet-5-5: 'disabled' is rejected; between_tools = no up-front thinking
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

    # ---- network (guarded) -------------------------------------------------
    def _guard(self):
        if not (self.allow_paid and os.environ.get("DRL_ALLOW_PAID") == "1"):
            raise PaidCallBlocked("paid Anthropic call blocked: needs allow_paid=True and DRL_ALLOW_PAID=1 "
                                  "(only after the owner approves the cost estimate)")

    def _http(self, method, path, body=None, beta=None):
        key = os.environ.get("ANTHROPIC_API_KEY")
        if not key:
            raise RuntimeError("ANTHROPIC_API_KEY not set")
        h = {"x-api-key": key, "anthropic-version": self.version, "content-type": "application/json"}
        req = urllib.request.Request(f"{self.API}{path}", method=method, headers=h,
                                     data=json.dumps(body).encode() if body is not None else None)
        with urllib.request.urlopen(req, timeout=120) as resp:
            raw = resp.read()
        return raw

    def count_tokens(self, r: GenRequest) -> int:
        """FREE endpoint (rate-limited); not a paid call."""
        p = self.params(r)
        body = {k: p[k] for k in ("model", "system", "messages", "thinking")}
        return json.loads(self._http("POST", "/messages/count_tokens", body))["input_tokens"]

    def submit(self, reqs) -> str:
        self._guard()
        d = json.loads(self._http("POST", "/messages/batches", {"requests": self.batch_lines(reqs)}))
        return d["id"]

    def wait(self, batch_id: str) -> dict:
        self._guard()
        while True:
            d = json.loads(self._http("GET", f"/messages/batches/{batch_id}"))
            if d.get("processing_status") == "ended":
                return d
            time.sleep(self.poll_s)

    def results(self, batch_id: str) -> list[GenResponse]:
        self._guard()
        raw = self._http("GET", f"/messages/batches/{batch_id}/results").decode()
        return [self.parse_result(json.loads(l)) for l in raw.splitlines() if l.strip()]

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

    def generate(self, reqs):
        bid = self.submit(reqs)
        self.wait(bid)
        return self.results(bid)


class ReplayBackend(Backend):
    """Serve frozen Message-Batches results (raw JSONL files, verbatim from Anthropic) by custom_id.
    Requests with no stored result are written to `pending_path` (batch-format) and returned as
    error='pending', so a later batch can be submitted and the run replayed deterministically."""
    name = "anthropic-batch-replay"

    def __init__(self, result_files, pending_path=None, model="claude-sonnet-5-5", effort="low", max_tokens=1024,
                 id_prefix=""):
        self.model = model
        self.parser = AnthropicBatchBackend(model=model, effort=effort, max_tokens=max_tokens)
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
