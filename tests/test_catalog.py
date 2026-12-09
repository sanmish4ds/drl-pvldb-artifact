import importlib.util, pathlib, sys
import pytest
from drl.catalog import load_ddl, load_ddl_file

ROOT = pathlib.Path(__file__).resolve().parents[1]
DDL = """
CREATE TABLE product_categories (category_id BIGINT PRIMARY KEY, parent_category_id BIGINT REFERENCES product_categories(category_id));
CREATE TABLE customers (customer_id BIGINT PRIMARY KEY, name VARCHAR(80));
CREATE TABLE orders (
  order_id BIGINT PRIMARY KEY,
  customer_id BIGINT NOT NULL,
  total_amount DECIMAL(14,2),
  status VARCHAR(20) CHECK (status IN ('paid','shipped','cancelled')),
  CONSTRAINT fk_c FOREIGN KEY (customer_id) REFERENCES customers(customer_id)
);
"""

def test_types_and_checks_do_not_create_junk_columns():
    c = load_ddl(DDL)
    assert c.tables["orders"] == ["order_id", "customer_id", "total_amount", "status"]

def test_fks_table_and_column_level_and_self_reference_not_an_edge():
    c = load_ddl(DDL)
    assert ("orders", "customers") in c.fks and ("product_categories", "product_categories") in c.fks
    assert c.graph.has_edge("orders", "customers") and __import__("networkx").number_of_selfloops(c.graph) == 0

def test_legacy_regex_loader_produced_junk_columns():
    p = ROOT / "legacy/drl_telemetry_harness.py"
    spec = importlib.util.spec_from_file_location("lh", p); h = importlib.util.module_from_spec(spec)
    sys.modules["lh"] = h; spec.loader.exec_module(h)
    tmp = ROOT / "results/_tmp_ddl"; tmp.mkdir(parents=True, exist_ok=True); (tmp / "x.sql").write_text(DDL)
    sg = h.load_schema_graph(tmp)
    assert "2)" in sg.by_source["x.sql"]["orders"]          # DECIMAL(14,2) split on the comma

@pytest.mark.parametrize("f,n", [("01_t1a_sales_order.sql", 10), ("02_t1b_university.sql", 10),
                                 ("03_t2a_portfolio_mgmt.sql", 48), ("04_t2b_healthcare.sql", 52),
                                 ("05_t3a_core_banking.sql", 177), ("06_t3b_insurance.sql", 168)])
def test_real_schemas_table_counts(f, n):
    p = ROOT / "_import/schemas/postgres" / f
    if not p.exists():
        pytest.skip("DDL not imported")
    c = load_ddl_file(p)
    assert len(c.tables) == n and all(cols for cols in c.tables.values())
    assert all(x.replace("_", "").isalnum() for cols in c.tables.values() for x in cols)
