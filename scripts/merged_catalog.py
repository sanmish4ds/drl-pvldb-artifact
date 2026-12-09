"""Merged large catalog for the external test: all 11 BIRD-dev databases + all 166 Spider databases
(test-suite-sql-eval tables.json; schemas only, used as realistic distractors), every table qualified as
<db>.<table> (lower case). A Spider db whose id collides with a BIRD db gets the suffix '_sp'. FK edges are
the declared foreign keys within each database. BIRD questions execute on their own SQLite file with that file
ATTACHed under its db name, so db-qualified SQL runs and references to any other database fail."""
import json
from pathlib import Path
import networkx as nx
ROOT = Path(__file__).resolve().parents[1]
BIRD = ROOT / "data/bird/dev_20240627"
SPIDER = ROOT / "data/spider/tables.json"

def _add(db, T, G, origin, src):
    names = [t.lower() for t in db["table_names_original"]]
    q = {n: f"{db['_id']}.{n}" for n in names}
    for n in names:
        T[q[n]] = []; G.add_node(q[n]); origin[q[n]] = src
    cols = db["column_names_original"]
    for ti, c in cols:
        if ti >= 0: T[q[names[ti]]].append(c.lower())
    for a, b in db["foreign_keys"]:
        ta, tb = names[cols[a][0]], names[cols[b][0]]
        if ta != tb: G.add_edge(q[ta], q[tb])

def merged_catalog(include_spider=True, spider_dbs=None):
    T, G, origin = {}, nx.Graph(), {}
    bird = json.loads((BIRD / "dev_tables.json").read_text())
    bids = {d["db_id"] for d in bird}
    for d in bird:
        d = dict(d, _id=d["db_id"]); _add(d, T, G, origin, "bird")
    if include_spider:
        for d in json.loads(SPIDER.read_text()):
            if spider_dbs is not None and d["db_id"] not in spider_dbs: continue
            d = dict(d, _id=d["db_id"] + ("_sp" if d["db_id"] in bids else "")); _add(d, T, G, origin, "spider")
    return T, G, origin

def bird_questions():
    dev = json.loads((BIRD / "dev.json").read_text())
    return [dict(i=i, db=q["db_id"], question=q["question"], evidence=q.get("evidence"), sql=q["SQL"]) for i, q in enumerate(dev)]
