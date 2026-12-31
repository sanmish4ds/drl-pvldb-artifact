# Schema routing artifact: PVLDB Vol. 20 (Jan 1, 2027 cycle)

**Paper:** *Is the Full Schema Still Enough at Scale? Schema Routing for Small In-House Models from 10 to 951 Tables [Experiment, Analysis & Benchmark]*  
**Author:** Sanjay Mishra, Independent Researcher, Raleigh, NC, USA  
**Current PDF (25 Dec 2026):** [`DRL_PVLDB_v20_human_v9_13.pdf`](DRL_PVLDB_v20_human_v9_13.pdf)  
**CMT abstract:** [`ABSTRACT_CMT.txt`](ABSTRACT_CMT.txt)

The study asks whether a model should see the full schema or a routed subset. It compares two frontier models, `claude-sonnet-5-5` and `gpt-5.4`, with two small in-house models, Qwen2.5-7B-Instruct and Qwen2.5-14B-Instruct. The workloads are a 1,000-question suite over six schemas (10 to 177 tables) and 500 BIRD questions on one merged catalog of 951 tables.

On the suite, with the same check and repair on both sides, the paper finds no evidence that the routers help the frontier models. On the 951-table catalog the frontier models still read the full schema well (Claude 72.2%, gpt-5.4 53.0% over 2 draws). The two Qwen models do not: after check and repair, Qwen2.5-14B is reported at 25.8% with all 951 tables and 37.0% when the model picks its own tables from a dense shortlist of 50. Several of those follow-up runs are **not** frozen in this repository. [`AUDIT.md`](AUDIT.md) lists every table and figure and says what is present.

DRL is the deterministic harness around the model: a bounded foreign-key router, fail-closed SQL admission, one repair turn, and read-only execution.

## Contents

| Path | What it is |
|---|---|
| `DRL_PVLDB_v20_human_v9_13.pdf` | Current paper (25 Dec 2026) |
| `ABSTRACT_CMT.txt` | Abstract copied from that PDF |
| `AUDIT.md` | Paper-to-repo audit |
| `archive/` | Superseded drafts, old CMT abstracts, and the Dec 14 `paper/` tree |
| `paper/` | Recovered Dec 25 LaTeX source (`main.tex`, `main.bbl`, `fig_recall_k.pdf`) and the current PDF |
| `src/drl/` | Router, admission, typing, NULL policy, plan gate, diagnostics |
| `tests/` | pytest suite |
| `scripts/` | Request builders, scorers, paired statistics, figure scripts |
| `scripts/mac/` | Local Ollama and commercial batch runners |
| `results/` | Frozen raw responses and scored records for the runs that were kept |
| `results/b0_checks/` | Recovered suite B0+checks raw responses and offline scored replay |
| `results/table5/` | Offline Table 5 gaps, McNemar, schema sign-flip, and TOST. Holm values are not reproduced |
| `results/recall_fig2.json` | Figure 2 suite and BIRD-XL recall curves |
| `results/figure_comparison.json` | Figure 2 BIRD-XL values compared with the published figure |
| `results/fig2_bird_xl.md` | BIRD-XL Figure 2 dataset source, hashes, and download steps |
| `results/dbfirst_offline.json` | Offline recomputation of Table 9 right-database rates and mean tables. Not original model output |
| `results/dbfirst_offline.md` | How to rerun the Table 9 database-selection columns |
| `_import/schemas/` | Suite DDL, seeds, 1,000 questions, hints |
| `data/spider/tables.json` | Spider schemas used as BIRD-XL distractors |
| `legacy/` | Earlier-version scripts kept to pin regressions |
| `FIXES.md` | Fix-to-test map |

## Not included (download separately)

- **BIRD dev**: not included. Figure 2 needs `dev.json` and `dev_tables.json` from Hugging Face `HAL-9001/bird-dev` at revision `837584317bf7e3d86a3f6d257bd5553b7e03e171` (CC BY-NC 4.0), placed under `data/bird/dev_20240627/`. Hashes and download steps are in `results/fig2_bird_xl.md`. `legacy/download_bird_dev.py` fetches the same dataset into `data/bird_data/`.
- **BEAVER** (gated on Hugging Face): `HF_TOKEN=... bash scripts/beaver_fetch.sh` writes to `data/beaver/`.
- **BEAVER embeddings:** `results/beaver/embeddings.jsonl.gz` is included.

BIRD-XL scoring and the new follow-up builders need `data/bird/`.

## Environment

```bash
python3 -m pip install -e .          # sqlglot, tiktoken, networkx
python3 -m pip install pytest numpy  # tests and retrieval scripts
cp .env.example .env                 # local DB passwords; git-ignored
set -a; source .env; set +a
pytest -q                            # DB-backed tests skip if no local DB
```

No credentials are stored in this repository. Variables are listed in `.env.example`.

Build the paper with the included `main.bbl` (do not run bibtex unless references change):

```bash
cd paper && pdflatex main.tex && pdflatex main.tex
```

The current PDF is `DRL_PVLDB_v20_human_v9_13.pdf` (also copied to `paper/main.pdf`).

Open-weight generation uses `scripts/mac/ollama_runner.py` (temperature 0, seed 7). Commercial batches use `scripts/mac/anthropic_batch_client.py` or `scripts/mac/openai_batch_client.py`. Checking the frozen numbers does not require new model calls.

## Reproduce each table and figure

All commands assume the repository root. Frozen files already hold the numbers that this artifact can check. Do not treat a missing results path as a zero.

### Table 1

Suite block (B0+checks vs hint-free B3 at k=10):

- B3NH@10: Claude `results/claude/k10/b3nh_pg/records.jsonl`; gpt-5.4 `results/gpt54/b3nh_pg/records.jsonl`; Qwen `results/allowlist_fix/q14/records.jsonl` and `results/q7/suite/records.jsonl`.
- B0+checks: recovered raw responses and scored replay in `results/b0_checks/`. In that replay, B2 is plain B0 and B3 is B0+checks. Frozen B0+checks EX: Claude 55.3, gpt-5.4 54.9, Qwen2.5-14B 48.2, Qwen2.5-7B 48.4. One Qwen2.5-7B question, `t1a-0217`, timed out (gold query and checked first attempt) and is marked pending in `results/b0_checks/scored/q7/pending.jsonl`. The aggregate still matches the paper.

Offline replay, no model calls. Needs the suite PostgreSQL from `scripts/setup_scratch_pg.sh`:

```bash
PGPORT=5439 python3 scripts/replay_b0_checks.py
```

The script defaults `--repo` to this checkout. It writes a fresh replay to `results/b0_checks/replay_out/` and does not overwrite the recovered `scored/` files.

BIRD-XL block (plain B0 vs DRL over dense, first attempt):

```bash
python3 scripts/bird_xl_stats.py q14 results/bird_xl/scored_q14/records.jsonl
python3 scripts/bird_xl_stats.py q7  results/bird_xl/scored_q7/records.jsonl
python3 scripts/bird_xl_gpt_stats.py results/bird_xl/scored_q7_gpt54/records.jsonl results/bird_xl/scored_q7/records.jsonl
```

Those files give Qwen 19.6 / 29.8 and 13.2 / 22.4, and gpt-5.4 draw 1 (53.2 / 46.2). The paper's gpt-5.4 means (53.0 / 47.4) need draw 2, which is absent. Claude's 72.2 / 60.8 has no raw data here.

### Table 2

```bash
python3 scripts/recompute_offline_stats.py
python3 scripts/paper_v20_analysis.py
```

Schema sizes, foreign-key degrees, reused names, and full-catalog tokens are in `results/offline_stats_ast_loader.json` and `results/paper_v20_analysis.json`.

### Table 3 (Claude suite)

```bash
python3 scripts/paired_stats.py results/claude/paired_pg_final/records.jsonl results/claude/bird/records.jsonl
python3 scripts/k10_stats.py
```

Raw batches: `results/claude/raw/`. Scored records: `results/claude/paired_pg_final/`, `results/claude/k10/paired_pg/`, `results/claude/k10/b3nh_pg/`.

### Table 4 (Qwen suite and BIRD dev)

```bash
python3 scripts/q14_stats.py
python3 scripts/q7_stats.py
```

Records: `results/allowlist_fix/q14/`, `results/q14/bird/`, `results/q7/suite/`, `results/q7/bird/`.

### Table 5

The printed table compares routed B3 with B0+checks. Recompute the gaps, exact McNemar p-values, schema sign-flip p-values, and the 16 equivalence verdicts from the frozen records:

```bash
python3 scripts/table5_reproduce.py --output results/table5/table5.json
```

Those columns match the December 25 paper. Holm-adjusted p-values are not reproduced: the paper uses a family of 31 suite and BIRD-dev tests and does not list them. `results/table5/holm_status.md` records that limit. The older TOST against plain B0 is a different comparison:

```bash
python3 scripts/tost_equivalence.py    # results/tost_equivalence.json
```

### Table 6 (BIRD-XL, first attempt)

Qwen and gpt-5.4 draw 1:

```bash
# scored records already frozen; rebuild stats with the Table 1 commands
python3 scripts/bird_xl.py score --tag jr --results results/bird_xl/results_q7_jr.jsonl --out results/bird_xl/scored_q7_jr
python3 scripts/bird_xl.py score --tag cr --results results/bird_xl/results_q7_cr.jsonl --out results/bird_xl/scored_q7_cr
```

JAR and CRUSH are 7B only. gpt-5.4 draw 2 and all Claude BIRD-XL draws are absent. To rebuild the shared prompts after downloading BIRD:

```bash
python3 scripts/bird_xl.py build --tag q14
python3 scripts/bird_xl.py build --tag q7
```

### Table 7

```bash
python3 scripts/table7_latency.py    # results/bird_xl/table7_tokens_latency.json
```

Qwen medians and gpt-5.4 draw-1 token means come from the frozen raw files. Claude's Table 7 columns have no raw data here.

### Table 8

```bash
python3 scripts/bird_xl_cluster.py results/bird_xl/scored_q14/records.jsonl
python3 scripts/bird_xl_cluster.py results/bird_xl/scored_q7/records.jsonl
python3 scripts/bird_xl_cluster.py results/bird_xl/scored_q7_gpt54/records.jsonl
```

Qwen rows can be recomputed from one draw. The paper's gpt-5.4 rows pool 2 draws; only draw 1 is here. Claude is absent.

### Table 9 (database-first) — partial

The right-database rates and mean table counts can be recomputed offline. This is a new recomputation from public BIRD metadata and the frozen embeddings, not the original model output. Download the metadata as in `results/fig2_bird_xl.md`, then:

```bash
python3 scripts/dbfirst_offline.py    # results/dbfirst_offline.json
```

Those six values match the December 25 paper: DB-dense 66.8% and 7.4 tables, DB-keyword 55.4% and 6.8, DB-gold 100% and 7.2. See `results/dbfirst_offline.md`.

The execution accuracies still need model responses, which are not in this repository:

```bash
python3 scripts/bird_xl_dbfirst.py build --tag q14
python3 scripts/bird_xl_dbfirst.py build --tag q7
# generate with scripts/mac/ollama_runner.py, then:
python3 scripts/bird_xl_dbfirst.py score --tag q14 --results <raw.jsonl> --out results/bird_xl/scored_q14_dbfirst
```

Table 9 stays partial. The 14B and 7B execution accuracies, the right-versus-wrong database split, and the check-and-repair results are still missing.

### Table 10 (LLMSEL, repair) — not yet run

First-attempt Qwen B0 / DRL / dense / DRL-over-dense numbers are the Table 6 files. Everything else in Table 10 is missing:

```bash
python3 scripts/bird_xl_llmsel.py build-select --tag q14
# run selector, then:
python3 scripts/bird_xl_llmsel.py build-sql --tag q14 --results <select_raw.jsonl>
python3 scripts/bird_xl_repair.py build --records results/bird_xl/scored_q14/records.jsonl \
    --manifest results/bird_xl/manifest_q14.json --tag q14
```

The selector prompt in `scripts/bird_xl_followup.py` is reconstructed from the paper; the PDF does not quote it. Do not invent the 37.0% LLMSEL figure or any checked-column number.

### Table 11 (suite retrievers)

```bash
python3 scripts/dense_stats.py q14
python3 scripts/dense_stats.py q7
```

`results/dense/dense_stats_q14.txt` and `dense_stats_q7.txt` hold the first-attempt and +admission rows. The B0+checks comparator is in `results/b0_checks/summary.json`.

### Table 12 (repair turns)

Read `repaired`, `repaired_correct`, and `initial_rejected` from:

- Claude k=5: `results/claude/paired_pg_final/summary.json`
- Claude k=10 hint-boosted: `results/claude/k10/paired_pg/summary.json`
- Claude k=10 hint-free: `results/claude/k10/b3nh_stats.json`
- Qwen: `results/allowlist_fix/q14_stats.json`, `results/q7/q7_stats.json`
- gpt-5.4: `results/gpt54/gpt54_stats.json`

### Figure 1

Covering split for Claude hint-free routing at k=5: `results/claude/paired_pg_final/records.jsonl` (`setup=B2NH`). The drawing itself is schematic.

### Figure 2

```bash
python3 scripts/recall_fig2.py    # results/recall_fig2.json
```

The suite panel can be recomputed from the DDL and `results/dense/embeddings_bge_m3.jsonl.gz`. The BIRD-XL panel needs `data/bird/dev_20240627/dev.json` and `dev_tables.json`. Download steps, the pinned revision, the CC BY-NC 4.0 license, and the SHA256 hashes are in `results/fig2_bird_xl.md`. `results/figure_comparison.json` records the comparison with the published December 25 figure: all 80 BIRD-XL values match, with a maximum absolute difference of 0.0040 percentage points. The older `scripts/recall_vs_k.py` does not draw Figure 2.

## Other paper analyses

```bash
python3 scripts/ex_by_source.py          # human vs bank split
python3 scripts/router_recall.py suite
python3 scripts/router_recall.py bird    # needs BIRD files
python3 scripts/bird_breakdown.py
python3 scripts/bird_xl_draws_stats.py results/bird_xl/scored_q7/records.jsonl results/bird_xl/scored_q7_draws_s*/records.jsonl
python3 scripts/scale_isolation.py
```

Catalog-growth EX: `results/q7/scale_ex.json`. BEAVER recall: `results/beaver/recall_all.json`.

Control contexts (oracle, padded oracle, random subset) are **not yet run**:

```bash
python3 scripts/bird_xl_controls.py build --tag q14
```

## Follow-up scripts added for the Dec 25 paper

These are marked **not yet run**. They write request files only after BIRD is downloaded. They do not ship result numbers.

| Script | Paper item |
|---|---|
| `scripts/bird_xl_dbfirst.py` | Table 9, DB rows of Table 10 |
| `scripts/bird_xl_llmsel.py` | LLMSEL / LLMSEL-fill |
| `scripts/bird_xl_repair.py` | Table 10 checked columns |
| `scripts/bird_xl_controls.py` | Section 3.2 control contexts |
| `scripts/replay_b0_checks.py` | Offline replay of recovered suite B0+checks responses |

## gpt-5.4 suite replication

```bash
bash scripts/score_gpt54.sh results/gpt54/raw_main_0{0,1,2,3,4,5,5b,6,6b,7}.jsonl results/gpt54/raw_repairs.jsonl
python3 scripts/gpt54_stats.py
```

Needs the scratch PostgreSQL from `scripts/setup_scratch_pg.sh`.

## Tests

```bash
pytest -q
```

On this revision: 159 passed, 28 skipped (DB-backed tests skip without a local PostgreSQL / MariaDB).
