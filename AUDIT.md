# Paper vs. repository audit (Dec 25, 2026 PDF)

Paper: `DRL_PVLDB_v20_human_v9_13.pdf`  
*Is the Full Schema Still Enough at Scale? Schema Routing for Small In-House Models from 10 to 951 Tables [Experiment, Analysis & Benchmark]*

This audit lists every table, figure, and numbered experiment in that PDF and says whether the code and the raw or scored results are in this repository. Status values:

- **present**: code and frozen results that support the paper numbers are here
- **partial**: some models, draws, or derived stats are here; the rest are not
- **code only, not yet run**: reconstruction scripts were added in this revision; no result files were invented
- **missing**: neither a dedicated script nor raw results are here

`paper/` holds the recovered Dec 25 LaTeX source. The Dec 14 source is in `archive/paper-2026-12-14/`.

## Tables

| Paper item | Code | Raw / scored results | Status |
|---|---|---|---|
| Table 1, suite rows (B0+checks vs B3 hint-free k=10) | B3 side: existing suite scorers. B0+checks: `scripts/replay_b0_checks.py` | B3NH@10 records exist for all four models. Recovered B0+checks raw and scored files are in `results/b0_checks/`. Frozen EX: 55.3 / 54.9 / 48.2 / 48.4. Qwen2.5-7B `t1a-0217` timed out and is pending | present |
| Table 1, BIRD-XL rows (plain B0 vs DRL over dense) | `scripts/bird_xl.py`, `scripts/bird_xl_stats.py`, `scripts/bird_xl_gpt_stats.py` | Qwen 14B/7B first-attempt records present. gpt-5.4 draw 1 present (B0 53.2, DRLD 46.2). Paper reports gpt-5.4 as the mean of 2 draws (53.0 / 47.4) and Claude 72.2 / 60.8 | partial |
| Table 2, suite schema graph | `scripts/recompute_offline_stats.py`, `scripts/paper_v20_analysis.py` | `results/offline_stats_ast_loader.json`, `results/paper_v20_analysis.json` | present |
| Table 3, Claude suite k=5 and k=10 | suite builders/scorers, `scripts/k10_stats.py`, `scripts/paired_stats.py` | `results/claude/paired_pg_final/`, `results/claude/k10/` | present |
| Table 4, Qwen suite and BIRD dev | `scripts/q14_stats.py`, `scripts/q7_stats.py`, `scripts/score_q14.py`, `scripts/score_bird.py` | `results/q14/`, `results/q7/`, `results/allowlist_fix/q14/` | present |
| Table 5, equal-checks gaps, Holm, schema tests, TOST | `scripts/table5_reproduce.py` recomputes gaps, McNemar, schema sign-flip, and TOST. Holm is not computed | `results/table5/table5.json` matches the printed gaps, McNemar p-values, schema p-values, and all 16 equivalence verdicts. Holm p-values 0.042 / 0.47 / 1.0 / 1.0 are not reproduced | partial |
| Table 6, BIRD-XL first attempt | `scripts/bird_xl.py`, JAR/CRUSH scripts, gpt-5.4 convert/stats | Qwen 14B/7B all five retrievers present. 7B JAR and CRUSH present. gpt-5.4 draw 1 present. gpt-5.4 draw 2 missing. Claude 3 draws missing. CRUSH token cell is a dash in the paper | partial |
| Table 7, input tokens and local latency | `scripts/table7_latency.py` (reads frozen raw files) | Qwen 7B/14B and gpt-5.4 draw 1 match the paper's token and Qwen latency figures. Claude columns missing | partial |
| Table 8, clustered tests by database | `scripts/bird_xl_cluster.py` | Qwen 14B/7B point estimates and up/tie/down match Table 8. gpt-5.4 paper rows pool 2 draws; only draw 1 is here. Claude missing | partial |
| Table 9, DB-keyword / DB-dense / DB-gold | selection columns: `scripts/dbfirst_offline.py`. Execution: `scripts/bird_xl_dbfirst.py` (**not yet run**) | `results/dbfirst_offline.json` is a new offline recomputation, not original raw output. Right-db 66.8 / 55.4 / 100 and mean tables 7.4 / 6.8 / 7.2 match the paper. Execution accuracies, the 43.1 vs 1.2 split, and check-and-repair results are missing | partial |
| Table 10, first attempt and checked, including LLMSEL / LLMSEL-fill | first-attempt Qwen retrievers: existing BIRD-XL files. LLMSEL: `scripts/bird_xl_llmsel.py`. DB rows: `scripts/bird_xl_dbfirst.py`. Checked column: `scripts/bird_xl_repair.py`. All three new scripts are **not yet run** | first-attempt B0/B2NH/DENSE/DRLD for Qwen present. LLMSEL, LLMSEL-fill, DB-dense, DB-gold, and every checked/repair number (including 25.8, 34.2, 37.0, 16.2, 27.8, 30.8) have **no raw data** | partial |
| Table 11, suite retrievers at k=10 | `scripts/dense_baselines.py`, `scripts/dense_stats.py` | `results/dense/`. First-attempt and +admission rows present. B0+checks comparator is in `results/b0_checks/` (48.2 / 48.4) | present |
| Table 12, repair-turn counts | existing B3 scorers | Claude k=5/k=10, Qwen, gpt-5.4 repair summaries present | present |

## Figures

| Paper item | Code | Results | Status |
|---|---|---|---|
| Figure 1, covering vs non-covering split for the agent-name example | illustrative; covering split is in the suite records | Claude B2NH k=5 covering 850 / 150 and EX 56.9 / 16.0 vs B0 56.0 / 47.3 recompute from `results/claude/paired_pg_final/records.jsonl` | present |
| Figure 2, recall vs K for five retrievers | `scripts/recall_fig2.py`. BIRD-XL needs the public BIRD metadata documented in `results/fig2_bird_xl.md` | `results/recall_fig2.json` has the suite curves (K=5 DRL all-gold 85.0%, mean recall 90.9%) and the BIRD-XL curves. A rerun matched the published panel: DRL all-gold 67.8% at K=30, and K=50 miss rates 5.8% / 8.0% / 9.0%. `results/figure_comparison.json`: 80 values, max abs diff 0.0040 pp. Older `results/recall_vs_k.json` stops at K=15 and has no dense retrievers | present |

## Other experiments named in the text

| Experiment | Code | Results | Status |
|---|---|---|---|
| Suite oracle, B1-hint, lexical, hint-boosted B2 | suite pipeline | Claude records present | present |
| gpt-5.4 suite B0 / B2NH / B3NH / oracle | `scripts/build_gpt54_requests.py`, `scripts/score_gpt54.sh`, `scripts/gpt54_stats.py` | `results/gpt54/` | present |
| BIRD dev Claude B0 / B2 / oracle, and k=10 | `scripts/score_bird.py`, k=10 builders | `results/claude/bird/`, `results/claude/k10/bird/` | present |
| Human vs bank split | `scripts/ex_by_source.py` | `results/ex_by_source.json` | present |
| Covering splits, join-column loss, k sweep | suite records, `scripts/recall_vs_k.py`, `scripts/router_recall.py` | present for the suite and BIRD | present |
| Router latency p50/p95 | `scripts/paper_v20_analysis.py` | `results/paper_v20_analysis.json` | present |
| BIRD-XL covering splits (gpt-5.4 56.0 / 7.8; 398 / 102) | `scripts/bird_xl.py score` | draw-1 scored records present | present |
| 7B sampled draws, temperature 0.7, seeds 1–3 | `scripts/bird_xl_draws_stats.py` | `results/bird_xl/results_q7_draws_s{1,2,3}.jsonl` | present |
| Control contexts: oracle, padded oracle, random subset | `scripts/bird_xl_controls.py` (**not yet run**) | none | code only, not yet run |
| BEAVER recall | `scripts/beaver_eval.py`, `scripts/router_recall.py` | `results/beaver/recall_all.json` (DRL 5.8%, dense 28.5%, DRLD 35.8%) | present |
| BEAVER EX sample | `scripts/beaver_eval.py` | scored BEAVER files present; paper treats EX as a floor | present |
| Catalog growth, offline recall | `scripts/scale_isolation.py` | `results/scale_isolation.json` | present |
| Catalog growth, 7B EX | `scripts/build_q7_scale_requests.py`, `scripts/score_q7_scale.py` | `results/q7/scale_ex.json` | present |
| Equal checks / B0+checks on the suite | `scripts/replay_b0_checks.py` | `results/b0_checks/`. Qwen2.5-7B `t1a-0217` timed out and is pending | present |
| Claude BIRD-XL, 3 draws | request prompts can reuse `scripts/bird_xl.py build` | none | missing |
| gpt-5.4 BIRD-XL draw 2 | same prompts as draw 1 | none | missing |
| Holm correction lists (31 / 36 / 56 tests) | none. The 31-test family is not listed in the paper or this repository | none. `results/table5/holm_status.md` records why the family was not reconstructed | missing |
| Schema-level clustered tests on the suite (Table 5) | `scripts/table5_reproduce.py` | `results/table5/table5.json` schema sign-flip p-values match Table 5 | present |

## Results in the paper with no raw data in this repository

B0+checks on the suite is restored in `results/b0_checks/` (Claude 55.3, gpt-5.4 54.9, Qwen2.5-14B 48.2, Qwen2.5-7B 48.4). One Qwen2.5-7B question, `t1a-0217`, timed out and is marked pending.

These paper numbers still cannot be recomputed from files in this tree:

1. **Table 5 Holm p-values** 0.042, 0.47, 1.0, and 1.0. The gaps, McNemar p-values, schema sign-flip p-values, and TOST verdicts are reproduced in `results/table5/table5.json`. The Holm family of 31 tests is not listed, so those four adjusted p-values are not reproduced.
2. **Claude on BIRD-XL**, all 3 draws: full catalog 72.6 / 71.8 / 72.2 (mean 72.2), dense 57.6 / 58.6 / 57.6 (mean 57.9), DRL over dense 60.6 / 61.2 / 60.6 (mean 60.8), covering-split 10.8–12.7 vs 59.8 and 72.9 vs 75.9, Table 7 Claude tokens 35,349 / 943 / 851, Table 8 Claude rows.
3. **gpt-5.4 BIRD-XL draw 2**: B0 52.8, dense 45.4, DRL over dense 48.6, and the two-draw means in Tables 1, 6, and 8 (B0 53.0, dense 46.2, DRLD 47.4, gaps −6.8 and −5.6).
4. **BIRD-XL control contexts**: 14B oracle 46.2, padded oracle 40.0, random 1.8; 7B 42.4, 34.6, 1.4.
5. **Database-first execution (Table 9)**: DB-dense 29.2 / 22.6, DB-keyword 24.0 / 18.2, DB-gold 40.2 / 34.0, 14B right-db 43.1 vs wrong-db 1.2, DB-gold vs DRLD +10.4. The right-database rates and mean table counts are recomputed in `results/dbfirst_offline.json`. That file is a new offline recomputation, not original model output.
6. **LLMSEL / LLMSEL-fill (Table 10)**: 14B first 34.2 / 32.0 and checked 37.0 / 37.8; 7B first 28.4 / 24.8 and checked 30.8 / 30.2; coverage 72.8 / 63.2 and 89.8 / 87.4; tokens 111 / 119 and 382 / 380; mean picks 2.2 and 2.5; shortlist cost about 1,960 tokens and 4.3 s / 2.0 s.
7. **BIRD-XL check and repair (Table 10 checked column)** for every condition: 14B full catalog 25.8, DRL router 26.8, dense 33.6, DRL over dense 34.2, DB-dense 32.2, DB-gold 43.4; 7B 16.2, 24.2, 27.6, 27.8, 27.2, 39.4; Section 4 DB-keyword checked 26.0 and 21.4.
8. **Allowlist sensitivity sentence**: applying the suite function allowlist on BIRD-XL would have rejected 20 answers for 14B and 27 for 7B.

Figure 2's BIRD-XL panel is restored in `results/recall_fig2.json`. Table 9's database-selection columns are recomputed in `results/dbfirst_offline.json`. The BIRD dataset itself is not committed. The groups above still lack the model outputs named there. Table 5 remains partial because the Holm values are not reproduced. Table 9 remains partial because its execution results are missing.
