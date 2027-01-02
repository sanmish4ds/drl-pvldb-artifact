"""Fail if a hosted frontier API host, SDK import, or paid-provider env var reappears in runnable code."""
from __future__ import annotations

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKIP_DIRS = {
    ".git", "results", "paper", "data", "official-template", "__pycache__",
    ".pytest_cache", "audit",
}
SCAN_SUFFIXES = {".py", ".sh", ".toml", ".example", ".yml", ".yaml"}
# Contiguous hostnames and SDK modules that would mean a hosted frontier call.
FORBIDDEN_SUBSTRINGS = (
    "api.openai.com",
    "api.anthropic.com",
    "generativelanguage.googleapis.com",
    "openrouter.ai",
    "api.x.ai",
    "api.deepseek.com",
    "api.mistral.ai",
    "ai-gateway.vercel",
    "OPENAI_API_KEY",
    "ANTHROPIC_API_KEY",
    "GEMINI_API_KEY",
    "GOOGLE_API_KEY",
    "DRL_ALLOW_PAID",
)
FORBIDDEN_IMPORTS = {
    "openai",
    "anthropic",
    "google.generativeai",
    "google.genai",
    "mistralai",
    "vertexai",
}


def _iter_files():
    for path in ROOT.rglob("*"):
        if not path.is_file():
            continue
        if any(part in SKIP_DIRS for part in path.parts):
            continue
        if path.name == "test_no_frontier_hosts.py":
            continue
        if path.suffix in SCAN_SUFFIXES or path.name in {".env.example"}:
            yield path


def test_no_frontier_hosts_or_keys_in_code():
    hits = []
    for path in _iter_files():
        text = path.read_text(encoding="utf-8", errors="replace")
        for needle in FORBIDDEN_SUBSTRINGS:
            if needle in text:
                hits.append(f"{path.relative_to(ROOT)}: {needle}")
    assert hits == [], "frontier API host or key reappeared:\n" + "\n".join(hits)


def test_no_frontier_sdk_imports():
    hits = []
    for path in _iter_files():
        if path.suffix != ".py":
            continue
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            names = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                names = [node.module]
            for name in names:
                top = name.split(".")[0]
                if name in FORBIDDEN_IMPORTS or top in FORBIDDEN_IMPORTS:
                    hits.append(f"{path.relative_to(ROOT)}: import {name}")
    assert hits == [], "frontier SDK import reappeared:\n" + "\n".join(hits)
