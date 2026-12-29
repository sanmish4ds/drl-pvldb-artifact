"""Deterministic helpers for the Dec 25 follow-up experiments. No model calls."""
import sys
from pathlib import Path

import networkx as nx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "src"))

from bird_xl_followup import (
    llmsel_fill_tables,
    llmsel_tables,
    parse_table_picks,
    pick_db_dense,
    pick_db_keyword,
    tables_of_db,
)
from bird_xl_cluster import sign_flip_p


T = [
    "shop.customers",
    "shop.orders",
    "shop.products",
    "other.customers",
    "other.logs",
]


def test_db_picks_use_the_owner_of_the_top_table():
    assert pick_db_dense(["shop.orders", "other.logs"]) == "shop"
    assert pick_db_keyword(["other.logs", "shop.orders"]) == "other"
    assert tables_of_db(T, "shop") == ["shop.customers", "shop.orders", "shop.products"]


def test_parse_picks_keeps_model_order_and_cap():
    text = '["shop.orders", "other.logs", "shop.orders", "missing.table", "shop.customers"]'
    assert parse_table_picks(text, T, cap=2) == ["shop.orders", "other.logs"]


def test_llmsel_falls_back_when_no_pick_matches():
    assert llmsel_tables([], ["shop.customers", "shop.orders"]) == ["shop.customers", "shop.orders"]
    assert llmsel_tables(["shop.products"], ["shop.customers"]) == ["shop.products"]


def test_llmsel_fill_appends_drld_order():
    filled = llmsel_fill_tables(["shop.products"], ["shop.customers", "shop.products", "shop.orders"], cap=3)
    assert filled == ["shop.products", "shop.customers", "shop.orders"]


def test_sign_flip_detects_a_uniform_shift():
    # 11 databases, every one positive: two-sided exact p = 2/2048
    delta = {f"db{i}": 0.1 for i in range(11)}
    assert sign_flip_p(delta) == 2 / 2048
    # a zero shift is never surprising
    assert sign_flip_p({f"db{i}": 0.0 for i in range(11)}) == 1.0


def test_drl_dense_shortlist_stays_inside_the_graph():
    from dense_baselines import drl_dense
    G = nx.Graph([("shop.orders", "shop.customers")])
    G.add_nodes_from(T)
    dense = ["shop.orders", "other.logs", "shop.customers", "shop.products", "other.customers"]
    sel = drl_dense(G, dense, k=3)
    assert sel[0] == "shop.orders"
    assert "shop.customers" in sel
    assert len(sel) == 3
