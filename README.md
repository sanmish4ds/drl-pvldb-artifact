# DRL artifact: PVLDB Vol. 20 (Jan 1, 2027 cycle)

**Paper:** *DRL: Bounded Schema Routing and Verifiable Admission for NL2SQL over Large OLTP Catalogs*
**Author:** Sanjay Mishra, Independent Researcher, Raleigh, NC, USA

DRL is a deterministic middleware layer between an LLM and an OLTP database. It routes each question to a
bounded, foreign-key-connected sub-schema, admits generated SQL only if a fail-closed parser proves it is a single
read-only query, allows one structured repair turn, and gates execution on the physical plan.

## Contents

| Path | What it is |
|---|---|
| `paper/` | LaTeX source (`main.tex`), references, figures, and the latest built PDF |
| `DRL_PVLDB_v20_draft_dec9.pdf` | Snapshot of the latest draft |
| `ABSTRACT_CMT_v3.txt` | Plain-text abstract for CMT (matches the PDF abstract) |
| `src/drl/` | DRL modules: router/context, admission, RAST typing, NULL policy, plan gate, diagnostics |
| `tests/` | pytest suite (unit + fake-model end-to-end runs) |
| `scripts/` | Request builders, scorers, paired statistics, figure scripts; `scripts/mac/` holds the local Ollama and Anthropic batch runners |
| `results/` | Frozen raw model responses (with prompt hashes) and every scored result file behind a number in the paper |
| `results/beaver/embeddings.jsonl.gz` | bge-m3 embeddings for BEAVER tables/questions (gzipped, 26 MB) |
| `audit/` | Blind 100-plan audit sheet (not yet labelled) |
| `_import/schemas/` | DDL, deterministic seeds, the 1,000-question suite (PostgreSQL and MySQL gold), hints |
| `legacy/` | Read-only copies of the earlier-version scripts, used to pin regressions |
| `official-template/` | Official PVLDB template (`vldbproceedings/VLDB-Template` @ `39c95f5`) |
| `FIXES.md`, `PUSH89_STATUS.md`, `JAN1_STATUS.md` | Fix-to-test map and run logs |

## Not included (download separately)

- **BIRD dev** (about 2.1 GB): `legacy/download_bird_dev.py`, place under `data/bird/`.
- **BEAVER** (gated on Hugging Face; request access on the `beaverbench/beaver-query` and `beaverbench/beaver-table` pages):
  `HF_TOKEN=... bash scripts/beaver_fetch.sh` writes to `data/beaver/`. The token is never printed.
- **BEAVER embeddings:** `results/beaver/embeddings.jsonl.gz` is included. To regenerate, run
  `python3 scripts/build_embed_inputs.py` and embed with local `bge-m3` through Ollama.

## Environment variables

No credentials are stored in this repository. Copy the placeholder file and fill in your local database passwords:

```bash
cp .env.example .env      # edit .env; it is git-ignored
set -a; source .env; set +a
```

Variables: `PGHOST`, `PGPORT`, `PGUSER`, `PGPASSWORD` (PostgreSQL); `MYSQL_HOST`, `MYSQL_PORT`, `MYSQL_USER`,
`MYSQL_PASSWORD`, `MYSQL_PWD_DRL`, `MYSQL_ROOT_PWD` (MySQL/MariaDB); `MSSQL_SA_PWD` (optional); `DB_DSN`,
`SCHEMA_PWD`, `ORA_SCHEMA_PWD`, `ORACLE_WALLET_PATH`, `ORACLE_WALLET_PWD` (optional Oracle). The schema shell
scripts stop with a message if a required password is unset. `_import/schemas/_setup_users.sql` takes the Oracle
owner password through `DEFINE schema_pwd = ...`.

## Reproduce

```bash
python3 -m pip install -e .            # sqlglot, tiktoken, networkx
pytest -q                              # unit + integration tests (DB-backed tests skip if no local DB)

# Offline analyses (no model calls)
python3 scripts/recompute_offline_stats.py
python3 scripts/ex_by_source.py        # EX split: 519 human-written vs 481 bank questions
python3 scripts/dense_stats.py ...     # retriever comparisons (see script docstrings)
python3 scripts/make_paper_figs.py

# Model runs (already frozen under results/; rerunning is optional)
#   open-weight: scripts/mac/ollama_runner.py (Ollama, temperature 0, seed 7)
#   commercial:  scripts/mac/anthropic_batch_client.py (paid; not needed to check the paper's numbers)

# Paper
cd paper && latexmk -pdf main.tex
python3 scripts/count_pages.py paper/main.pdf   # counted pages excluding references
```

Commercial batches used for the paper cost US$17.64 in total (claude-sonnet-5-5).
