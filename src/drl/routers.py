"""Context setups and routing-quality metrics.

Setups (all serialize `table(col, ...)` lines, sorted, via drl.context.serialize_context):
  B0      full catalog of the question's schema
  B1      curated tier hint text (verbatim)
  LEX     BM25 lexical top-k over tables, greedily filled to the SAME token budget as B2
  B2      DRL router (seeds + 1-hop FK expansion, hint boost), k=5 -- faithful port of the
          legacy prune_context_subgraph, run on the AST catalog
  B2NH    DRL router with hints disabled (needed for BIRD/BEAVER)
  ORACLE  exactly the gold base tables T(q)
  B3      B2 context + admission/rewrite/repair (context identical to B2)
"""
from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass, field

import networkx as nx
import sqlglot
import tiktoken
from sqlglot import exp

from .context import serialize_context

SETUPS = ("B0", "B1", "LEX", "B2", "B2NH", "ORACLE", "B3")
_ENC = tiktoken.get_encoding("o200k_base")
_TOK_RE = re.compile(r"[a-z][a-z0-9_]{2,}")


def ntok(text: str) -> int:
    return len(_ENC.encode(text))


def _tokenize(text: str) -> set[str]:
    return set(_TOK_RE.findall(text.lower()))


# ------------------------------------------------------------- DRL router
def drl_route(tables: dict[str, list[str]], graph: nx.Graph, question: str,
              hints: dict[str, str] | None = None, max_tables: int = 5, n_seeds: int = 3) -> list[str]:
    """Port of legacy drl_telemetry_harness.prune_context_subgraph (same scoring/tie-breaks)."""
    q = _tokenize(question)
    scores: dict[str, int] = {}
    for t, cols in tables.items():
        hit = len(q & (_tokenize(t.replace("_", " ")) | _tokenize(" ".join(cols))))
        if hints:
            for blob in hints.values():
                if t.upper() in blob.upper():
                    hit += 2
        if hit:
            scores[t] = hit
    if not scores:
        return list(tables.keys())[:max_tables]
    deg = lambda v: graph.degree(v) if graph.has_node(v) else 0  # noqa: E731
    seeds = sorted(scores, key=lambda v: (scores[v], deg(v)), reverse=True)[:n_seeds]
    sel = set(seeds)
    cand: dict[str, int] = {}
    for s in seeds:
        if graph.has_node(s):
            for n in graph.neighbors(s):
                if n not in sel:
                    cand[n] = max(cand.get(n, 0), deg(n))
    for n in sorted(cand, key=cand.get, reverse=True):
        if len(sel) >= max_tables:
            break
        sel.add(n)
    return sorted(sel)[:max_tables]


# ------------------------------------------------------------- lexical BM25 top-k
class BM25Tables:
    def __init__(self, tables: dict[str, list[str]], k1: float = 1.2, b: float = 0.75):
        self.names = list(tables)
        self.docs = [Counter(_TOK_RE.findall((t.replace("_", " ") + " " + t + " " + " ".join(c)).lower()))
                     for t, c in tables.items()]
        self.avgdl = sum(sum(d.values()) for d in self.docs) / max(1, len(self.docs))
        df = Counter(w for d in self.docs for w in d)
        n = len(self.docs)
        self.idf = {w: math.log(1 + (n - f + 0.5) / (f + 0.5)) for w, f in df.items()}
        self.k1, self.b = k1, b

    def rank(self, question: str) -> list[str]:
        q = _TOK_RE.findall(question.lower())
        out = []
        for name, d in zip(self.names, self.docs):
            dl = sum(d.values())
            s = sum(self.idf.get(w, 0) * d[w] * (self.k1 + 1) /
                    (d[w] + self.k1 * (1 - self.b + self.b * dl / self.avgdl)) for w in q if w in d)
            out.append((s, name))
        out.sort(key=lambda x: (-x[0], x[1]))
        return [n for _, n in out]


def lex_topk_budget(bm25: BM25Tables, tables: dict[str, list[str]], question: str, token_budget: int) -> list[str]:
    """Add tables in BM25 order while the serialized context stays within token_budget (>=1 table)."""
    chosen: list[str] = []
    for t in bm25.rank(question):
        trial = chosen + [t]
        if ntok(serialize_context({x: tables[x] for x in trial})) <= token_budget or not chosen:
            chosen = trial
        if ntok(serialize_context({x: tables[x] for x in chosen})) >= token_budget:
            break
    return sorted(chosen)


# ------------------------------------------------------------- gold-side analysis
def gold_tables(sql: str, dialect: str = "postgres") -> set[str]:
    tree = sqlglot.parse_one(sql, read=dialect)
    ctes = {c.alias_or_name.lower() for c in tree.find_all(exp.CTE)}
    return {t.name.lower() for t in tree.find_all(exp.Table) if t.name} - ctes


def gold_join_columns(sql: str, dialect: str = "postgres") -> set[tuple[str, str]]:
    """(table, column) pairs on either side of column = column predicates between different aliases."""
    tree = sqlglot.parse_one(sql, read=dialect)
    alias = {}
    for t in tree.find_all(exp.Table):
        alias[(t.alias_or_name or t.name).lower()] = t.name.lower()
    out = set()
    for eq in tree.find_all(exp.EQ):
        l, r = eq.left, eq.right
        if isinstance(l, exp.Column) and isinstance(r, exp.Column) and l.table and r.table \
                and l.table.lower() != r.table.lower():
            for c in (l, r):
                out.add((alias.get(c.table.lower(), c.table.lower()), c.name.lower()))
    return out


_LINE_RE = re.compile(r"^\s*([A-Za-z_][\w]*)\s*\((.*)\)\s*$")


def parse_context(text: str) -> dict[str, set[str]]:
    """Recover {table: columns} from any serialized context (also curated hint text)."""
    out: dict[str, set[str]] = {}
    for line in text.splitlines():
        m = _LINE_RE.match(line)
        if m:
            out[m.group(1).lower()] = {c.strip().split()[0].lower() for c in m.group(2).split(",") if c.strip()}
    return out


@dataclass
class RouteMetrics:
    n_gold: int
    recall: float
    covering: bool
    join_cols_total: int
    join_cols_retained: int
    join_safe: bool
    minimal: bool
    excess: int | None
    visible: list[str] = field(default_factory=list)


def _join_safe(gold: set[str], vis: set[str], g: nx.Graph) -> bool:
    if not gold <= vis:
        return False
    if len(gold) <= 1:
        return True
    sub = g.subgraph(vis)
    start = next(iter(gold))
    if start not in sub:
        return False
    comp = nx.node_connected_component(sub, start)
    return gold <= comp


def min_join_safe_size(gold: set[str], g: nx.Graph) -> int | None:
    """|V*_q|: exact for |T|<=2 (shortest path), 2-approx Steiner tree otherwise. None if disconnected."""
    gold = {t for t in gold if t in g}
    if not gold:
        return None
    if len(gold) == 1:
        return 1
    try:
        if len(gold) == 2:
            a, b = sorted(gold)
            return len(nx.shortest_path(g, a, b))
        from networkx.algorithms.approximation import steiner_tree
        comp = nx.node_connected_component(g, next(iter(gold)))
        if not gold <= comp:
            return None
        return steiner_tree(g.subgraph(comp), list(gold)).number_of_nodes()
    except nx.NetworkXNoPath:
        return None


def route_metrics(context_text: str, gold_sql: str, graph: nx.Graph, dialect: str = "postgres") -> RouteMetrics:
    vis_map = parse_context(context_text)
    vis = set(vis_map)
    gold = gold_tables(gold_sql, dialect)
    jc = gold_join_columns(gold_sql, dialect)
    kept = sum(1 for t, c in jc if t in vis_map and c in vis_map[t])
    js = _join_safe(gold, vis, graph)
    minimal = js and all(not _join_safe(gold, vis - {v}, graph) for v in vis)
    m = min_join_safe_size(gold, graph)
    return RouteMetrics(n_gold=len(gold), recall=(len(gold & vis) / len(gold)) if gold else 1.0,
                        covering=gold <= vis, join_cols_total=len(jc), join_cols_retained=kept,
                        join_safe=js, minimal=minimal,
                        excess=(len(vis) - m) if (js and m is not None) else None, visible=sorted(vis))


# ------------------------------------------------------------- build all contexts
def build_contexts(question: str, gold_sql: str, tables: dict[str, list[str]], graph: nx.Graph,
                   hint_text: str | None, hints_for_boost: dict[str, str] | None,
                   bm25: BM25Tables | None = None, dialect: str = "postgres", k: int = 5) -> dict[str, str]:
    ser = lambda ts: serialize_context({t: tables[t] for t in ts if t in tables})  # noqa: E731
    ctx = {"B0": ser(tables)}
    if hint_text is not None:
        ctx["B1"] = hint_text
    b2 = ser(drl_route(tables, graph, question, hints_for_boost, k))
    ctx["B2"] = b2
    ctx["B3"] = b2
    ctx["B2NH"] = ser(drl_route(tables, graph, question, None, k))
    bm25 = bm25 or BM25Tables(tables)
    ctx["LEX"] = ser(lex_topk_budget(bm25, tables, question, ntok(b2)))
    ctx["ORACLE"] = ser(sorted(gold_tables(gold_sql, dialect) & set(tables)))
    return ctx


def set_metrics(selected: set[str], gold: set[str], graph: nx.Graph) -> dict:
    """Table-set metrics without re-parsing a serialized context (for BIRD/BEAVER names with spaces)."""
    sel = {s.lower() for s in selected}
    gold = {g.lower() for g in gold}
    js = _join_safe(gold, sel, graph)
    return {"recall": (len(gold & sel) / len(gold)) if gold else 1.0, "covering": gold <= sel,
            "join_safe": js, "minimal": js and all(not _join_safe(gold, sel - {v}, graph) for v in sel),
            "n_selected": len(sel), "n_gold": len(gold)}
