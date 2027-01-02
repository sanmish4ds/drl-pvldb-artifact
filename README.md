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
| `DRL_PVLDB_v20_draft_gpt54.pdf` | Snapshot of the latest draft (adds the gpt-5.4 replication); `DRL_PVLDB_v20_draft_dec9.pdf` is the earlier Dec 9 snapshot |
| `ABSTRACT_CMT_v3.txt` | Plain-text abstract for CMT (matches the PDF abstract) |
| `src/drl/` | DRL modules: router/context, admission, RAST typing, NULL policy, plan gate, diagnostics |
| `tests/` | pytest suite (unit + fake-model end-to-end runs) |
| `scripts/` | Request builders, scorers, paired statistics, figure scripts; `scripts/mac/` holds the local token-gated generation runners |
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

Live generation uses the owner's self-hosted model, not a hosted frontier API:

| Variable | Meaning |
|---|---|
| `LOCAL_LLM_URL` | Gate base URL, no trailing path (example: `https://sanjays-mac-mini.tailba1f96.ts.net`) |
| `LOCAL_LLM_TOKEN` | Bearer token for the gate. Never commit this value. |
| `LOCAL_LLM_MODEL` | Model id (default `qwen2.5:7b-instruct`) |
| `LOCAL_LLM_TIMEOUT` | Optional per-request timeout in seconds (default 600) |

Each request is `POST {LOCAL_LLM_URL}/v1/chat/completions` with header `Authorization: Bearer <LOCAL_LLM_TOKEN>`.
The gate must allow that path (and `POST /api/chat` if a caller uses the native Ollama shape).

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
#   set LOCAL_LLM_URL, LOCAL_LLM_TOKEN, LOCAL_LLM_MODEL
#   python3 scripts/mac/ollama_runner.py requests.jsonl out_results.jsonl
#   python3 scripts/mac/local_batch_runner.py requests.jsonl out_results.jsonl
# Hosted batch clients were replaced by the same local runner. Paper numbers are scored from frozen outputs.

# Paper
cd paper && latexmk -pdf main.tex
python3 scripts/count_pages.py paper/main.pdf   # counted pages excluding references
```

The paper's frozen commercial runs (claude-sonnet-5-5, gpt-5.4) stay under `results/` for scoring.
New generation goes only to the local model. A 7B / 32k-context model will not match frontier SQL quality,
strict JSON-schema decoding, vision, or hosted batch throughput.

## gpt-5.4 replication (Dec 10, 2026)

Second commercial model on the suite: B0, the oracle, and hint-free B2/B3 at k=10 (3,000 first-attempt requests plus 23 repair turns; OpenAI Batch API, reasoning effort none).
Total gpt-5.4 spend US$4.52 (main 3,000 requests $4.46, 21-request pilot $0.03, 23 repair turns $0.03).

| Path | What it is |
|---|---|
| `results/gpt54/requests_gpt54*.jsonl` | Request files (main, pilot, repairs) |
| `results/gpt54/raw_main_*.jsonl`, `raw_repairs.jsonl`, `pilot_raw.jsonl` | Verbatim OpenAI batch outputs (`raw_main_06.errors.jsonl`: the two 503s that were resubmitted as `raw_main_06b.jsonl`) |
| `results/gpt54/paired_pg/`, `results/gpt54/b3nh_pg/` | Replay-scored records on the scratch PostgreSQL (port 5439) |
| `results/gpt54/gpt54_stats.json` | Paired stats: gpt-5.4 vs. B0 and vs. claude-sonnet-5-5 (exact McNemar, bootstrap 95% CI) |

Reproduce the scoring (free; needs the scratch PostgreSQL from `scripts/setup_scratch_pg.sh`):

```bash
bash scripts/score_gpt54.sh results/gpt54/raw_main_0{0,1,2,3,4,5,5b,6,6b,7}.jsonl results/gpt54/raw_repairs.jsonl
python3 scripts/gpt54_stats.py
```

## EA&B revision (Dec 13-14, 2026): BIRD-XL baselines, gpt-5.4 on BIRD-XL, repeated draws, TOST

The paper is retitled *When Does Schema Routing Help NL2SQL? A Paired Measurement over Large OLTP and Merged Catalogs [Experiment, Analysis & Benchmark]*. Source: `paper/main.tex`; built PDF: `DRL_PVLDB_v20_draft_eab.pdf`; abstract: `ABSTRACT_CMT_v5.txt`.

| Path | What it is |
|---|---|
| `scripts/tost_equivalence.py` -> `results/tost_equivalence.json` | TOST equivalence tests (margins 2 and 3 EX points) for the suite's "no difference" comparisons |
| `scripts/bird_xl_jar.py` -> `results/bird_xl/requests_jr_xl.jsonl`, `manifest_jr.json` | JAR-style selector (our reimplementation) |
| `scripts/bird_xl_crush.py` -> `results/bird_xl/requests_crush_halluc.jsonl`, `crush_segments.jsonl`, `crush_seg_emb.jsonl`, `requests_cr_xl.jsonl`, `manifest_cr.json` | CRUSH-style baseline (our reimplementation): schema hallucination, segment embeddings, greedy retrieval |
| `results/bird_xl/results_q7_jr.jsonl`, `results_q7_cr.jsonl`, `results_crush_halluc.jsonl` | Local Qwen2.5-7B outputs (Ollama) for JAR-style, CRUSH-style, and the CRUSH hallucination step |
| `results/bird_xl/scored_q7_jr/`, `scored_q7_cr/`, `scored_q7_gpt54/` | Scored records |
| `results/bird_xl/xl_stats_q7_all.json` | Paired stats over all 7B BIRD-XL conditions including JAR and CRUSH |
| `results/gpt54_xl/raw_*.jsonl`, `results_gpt54_xl.jsonl` | gpt-5.4 Batch outputs on BIRD-XL (B0, router, dense, hybrid, DRL over dense; 2,500 requests) and their converted form |
| `results/bird_xl/xl_stats_gpt54.json` | gpt-5.4 per-condition EX with Wilson CIs, paired vs gpt-5.4 B0 and vs 7B |
| `results/bird_xl/results_q7_draws_s{1,2,3}.jsonl`, `scored_q7_draws_s*/`, `draws_stats_q7.json` | Repeated sampled draws (temperature 0.7, seeds 1-3) for B0 and DRLD with 7B |

Reproduce the numbers from the frozen outputs (no model calls):

```bash
# 7B JAR-style and CRUSH-style on BIRD-XL, then paired stats over all 7B conditions
python3 scripts/bird_xl.py score --tag jr --results results/bird_xl/results_q7_jr.jsonl --out results/bird_xl/scored_q7_jr
python3 scripts/bird_xl.py score --tag cr --results results/bird_xl/results_q7_cr.jsonl --out results/bird_xl/scored_q7_cr
cat results/bird_xl/scored_q7/records.jsonl results/bird_xl/scored_q7_jr/records.jsonl results/bird_xl/scored_q7_cr/records.jsonl > /tmp/xl_all.jsonl
python3 scripts/bird_xl_stats.py q7_all /tmp/xl_all.jsonl

# gpt-5.4 on BIRD-XL
python3 scripts/gpt54_xl_convert.py results/gpt54_xl/results_gpt54_xl.jsonl results/gpt54_xl/raw_main.jsonl results/gpt54_xl/raw_main_missing.jsonl results/gpt54_xl/raw_b0_all.jsonl
python3 scripts/bird_xl.py score --tag q7 --results results/gpt54_xl/results_gpt54_xl.jsonl --out results/bird_xl/scored_q7_gpt54
python3 scripts/bird_xl_gpt_stats.py results/bird_xl/scored_q7_gpt54/records.jsonl results/bird_xl/scored_q7/records.jsonl

# Repeated draws
for s in 1 2 3; do python3 scripts/bird_xl.py score --tag q7 --results results/bird_xl/results_q7_draws_s$s.jsonl --out results/bird_xl/scored_q7_draws_s$s; done
python3 scripts/bird_xl_draws_stats.py results/bird_xl/scored_q7/records.jsonl results/bird_xl/scored_q7_draws_s*/records.jsonl

# TOST
python3 scripts/tost_equivalence.py
```

The request files for the BIRD-XL draws and gpt-5.4 runs are derived from `results/bird_xl/requests_q7_xl.jsonl` (the draws use its B0 and DRLD lines; the gpt-5.4 files wrap the same prompts).
