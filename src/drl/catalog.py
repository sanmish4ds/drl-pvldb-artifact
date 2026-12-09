"""AST-based catalog loader (replaces the regex loader in legacy drl_telemetry_harness.py).

The legacy loader split each CREATE TABLE body on commas, so types such as
DECIMAL(14,2) and CHECK (status IN ('paid','shipped',...)) produced junk "columns"
('2)', "'paid'", ...) that were serialized into B0/B2 prompts. This loader parses the
DDL with sqlglot and keeps only real column definitions plus declared foreign keys
(column-level REFERENCES and table-level FOREIGN KEY ... REFERENCES).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import networkx as nx
import sqlglot
from sqlglot import exp


@dataclass
class Catalog:
    tables: dict[str, list[str]] = field(default_factory=dict)
    fks: list[tuple[str, str]] = field(default_factory=list)   # (child, parent)
    graph: nx.Graph = field(default_factory=nx.Graph)


def load_ddl(text: str, dialect: str = "postgres") -> Catalog:
    cat = Catalog()
    for stmt in sqlglot.parse(text, read=dialect):
        if not isinstance(stmt, exp.Create) or not isinstance(stmt.this, exp.Schema):
            continue
        if (stmt.args.get("kind") or "").upper() != "TABLE":
            continue
        name = stmt.this.this.name.lower()
        cols: list[str] = []
        for e in stmt.this.expressions:
            if isinstance(e, exp.ColumnDef):
                cols.append(e.name.lower())
                for c in e.args.get("constraints") or []:
                    ref = c.find(exp.Reference)
                    if ref is not None:
                        cat.fks.append((name, ref.find(exp.Table).name.lower()))
            else:
                fk = e if isinstance(e, exp.ForeignKey) else e.find(exp.ForeignKey)
                if fk is not None:
                    ref = fk.find(exp.Reference)
                    if ref is not None:
                        cat.fks.append((name, ref.find(exp.Table).name.lower()))
        cat.tables[name] = cols
        cat.graph.add_node(name)
    for a, b in cat.fks:
        if a != b:
            cat.graph.add_edge(a, b)
    return cat


def load_ddl_file(path: str | Path, dialect: str = "postgres") -> Catalog:
    return load_ddl(Path(path).read_text(encoding="utf-8"), dialect)
