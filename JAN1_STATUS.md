# DRL -> PVLDB Vol. 20, Jan 1 2027 cycle — status (Nov 29 2026, ~2:45 AM ET)
Target: CMT opens Dec 20; abstract Dec 25; paper Jan 1, 8 PM ET. NOTHING SUBMITTED.

## Latest draft
- DRL_PVLDB_v20_draft_jan1.pdf (13 pp total; 11.963 counted pp excl. refs; 0 errors, 0 undefined refs, 0 overfull, fonts embedded, no PENDING markers).
- Source paper/main.tex (backup of the Nov 24 push89 state: paper/main.tex.pre_jan1.bak). CMT abstract: ABSTRACT_CMT_v3.txt (matches PDF abstract).

## Changes this pass (free, no model calls)
- New offline analysis scripts/ex_by_source.py -> results/ex_by_source.json (EX split 519 human vs 481 bank questions; reproduces all paper totals). Added "By question source" paragraph.
- Abstract: "matches full-catalog accuracy" -> "stays within 1.6 points"; replaced the dense/hybrid 20%-tokens sentence with the BIRD-XL result (FK closure over dense seeds +10.2/+9.2 vs 21.7k-token full catalog, p<0.001).
- BIRD-XL: states 32k model window (verified num_ctx 32768, max prompt 21,880 tokens; nothing truncated).
- Related work: CRUSH4SQL, JAR, DBCopilot, long-context NL2SQL (Chung et al., PVLDB 18) — bib verified against ACL Anthology/arXiv/PVLDB.
- RQ1–RQ4 labels in Sec. 6 intro; k=5/k=10 consistency in Sec. 2 and 3.1; "earlier, unpublished version" wording.
- Removed both PENDING markers: plan-audit -> "We have not validated the gate's verdicts against a human plan audit."; artifact tag mention dropped.
- Stale text fixed (BEAVER no longer "planned"/"pending"). Trims: Three-practices paragraph, release-gating list, cost itemization, tier detail, latency-history sentence.

## Blocking before submission
1. Artifact: https://github.com/sanmish4ds/SQLclMCP does NOT contain the v20 DRL code/results (top level is the SQLcl MCP app). Abstract says "All artifacts are public". Needs a push (user approval) or a new repo + URL change. Before publishing: replace hard-coded local DB passwords in tests/conftest.py, scripts/trap_crosstab.py, scripts/verify_gold_pg.py, _import/schemas/{_lib.sh,run_all_*.sh,seed/dbio.py} with env vars; exclude data/bird (2.1G) and data/beaver dumps (ship fetch scripts).
2. Optional: Sanjay labels audit/plan_audit_sheet.csv (100 plans, blind) -> scripts/score_plan_audit.py -> restore a precision sentence.

## Dec 9 2026 (~11:40 AM ET) — secret cleanup for artifact
- Box workspace had no git repo; `git init` done locally (no remote, no commit).
- Replaced hard-coded DB credentials with env reads: tests/conftest.py, scripts/trap_crosstab.py, scripts/verify_gold_pg.py,
  src/drl/suite.py (removed defaults), _import/schemas/seed/dbio.py (4 defaults incl. MSSQL), _import/schemas/seed/verify_tier1.py (Oracle pwd + wallet pwd),
  _import/schemas/_lib.sh (4 fallbacks -> required ${VAR:?}), _import/schemas/_setup_users.sql (literal -> &schema_pwd),
  legacy docstrings (drl_telemetry_harness.py, measure_psc_model_sql.py, rerun_trap_manifest_postgres.py).
- Added .env.example (placeholders) and .gitignore (data/bird, data/beaver, _import/data/bird_data, _import/*.tgz, .env*, caches, *.bak).
- Pre-edit copies (contain secrets) kept OUTSIDE the tree: /workspace/drl-secret-clean-backups/
- _import/drl_phase2_bundle.tgz contains credential literals -> gitignored.
- No API tokens / HF tokens / private keys found in the tree.
- NOT pushed: no DRL-artifact remote exists; ~/SQLclMCP (Mac mini) is the unrelated SQLcl MCP app repo.
- pytest: 153 passed, 28 skipped. Paper rebuilt: DRL_PVLDB_v20_draft_dec9.pdf (text identical to jan1).

## Dec 9 (turn 4): gpt-5.4 run BLOCKED; free paper edits done
- OpenAI Batch submit of the 21-request pilot returned HTTP 400 `billing_hard_limit_reached` (account hard limit). No batch was created, $0 spent. File upload (purpose=batch) had succeeded before the batch create. No retries, no other key used.
- Ready to run once the OpenAI limit is raised: scripts/build_gpt54_requests.py (3,000 reqs: B0, ORACLE, B2NH@10; est. ~$6.5 at effort=none), scripts/mac/openai_batch_client.py, requests on Mac mini ~/research/drl-gpt54/.
- Paper: abstract/intro/contributions/conclusion now lead with BIRD-XL; Measurement Lessons cut to 2 paragraphs + table. 11.912 counted pages (13 total). Output DRL_PVLDB_v20_draft_xllead.pdf. ABSTRACT_CMT_v3.txt updated (matches PDF).

## Dec 9 23:55 ET: gpt-5.4 run state (paused, resume from here)
Mac mini dir ~/research/drl-gpt54 (requests_gpt54.jsonl md5 5dc4ce05378ee2b73e0801d25d0af113, 3000 reqs: B0, ORACLE, k10 B2NH). Split in 8 chunks (1.5 MB each).
- pilot 21 reqs: batch_6b1a114cc24c81909f6b4a71d73b4790 completed (pilot_raw.jsonl; 19,044 in / 1,285 out; ~$0.03)
- chunks 0-4: completed, raw_main_00..04.jsonl (spend upper bound $3.001)
- chunk 5: batch_6b1a198d85748190873e26086e5e1505, straggler 161/162 for >1h, CANCELLED (kept 161: raw_main_05.jsonl, ~$0.52); missing t3a-0219__B0 resubmitted alone: batch_6b1a2f155f50819099cf4fac97b13cb8 completed -> raw_main_05b.jsonl ($0.006)
- chunk 7: batch_6b1a291a28ac81908f3030738df9e021 completed -> raw_main_07.jsonl ($0.125; 48,377 in / 8,525 out)
- chunk 6: batch_6b1a2918b6b88190adc0a2384d0cc021 (892 reqs) 890/892 for >30 min, CANCEL requested 23:49 (chunk 5's cancel took ~26 min). When status=cancelled: download output (output_file_id) as raw_main_06.jsonl, find the <=2 custom_ids in chunk 6 (chunk split rule: scripts in run_chunks.py/submit_chunk.py, 1.5 MB) missing from it, resubmit ONLY those as one batch. Do NOT resubmit anything else.
- No driver running (killed). Total spend so far est. ~$4.5 upper bound (chunk 6 usage unknown until finalised); cap $15.
- Box (new box, replaced mid-run): installed postgresql-17 server; scratch cluster via scripts/setup_scratch_pg.sh (port 5439, trust, /workspace/drl-pgdata). Seeded DB validated: replaying Sonnet B0/ORACLE reproduces 1998/2000 frozen outcomes; t1a-0217 gold query is 5.3 s on this box (5 s timeout) -> gold_error here only; drop it from paired comparisons (gpt54_stats.py already drops gold_error qids).
- Remaining: (1) finish chunk 6 as above; (2) bash scripts/score_gpt54.sh results/gpt54/raw_main_0*.jsonl (needs raw_main_06 + 05b) -> results/gpt54/paired_pg, b3nh_pg, pending_repairs.jsonl; (3) python3 scripts/gpt54_repairs_to_requests.py results/gpt54/b3nh_pg/pending_repairs.jsonl > requests_gpt54_repairs.jsonl, submit via openai_batch_client.py from Mac mini (est. < $0.3), re-run score script with repairs raw appended; (4) python3 scripts/gpt54_stats.py; (5) paper tables/text; rebuild; secret scan; push.

## Dec 10 01:00 ET: gpt-5.4 run COMPLETE
- chunk 6 batch_6b1a2918b6b88190adc0a2384d0cc021 -> cancelled 00:15 ET; output downloaded as raw_main_06.jsonl (890 ok). Missing 2 (k10_t2a-0068__B2NH, k10_t3a-103__B2NH; both 503 server_is_overloaded) resubmitted alone: batch_6b1a3b8154508190bdb4eb15a0055c50 completed -> raw_main_06b.jsonl. All 3,000 main requests present.
- Scored; 23 repair turns (k10nh_*__B3__r1): batch_6b1a3cb849cc8190bb5e79ffdc1a883a completed -> raw_repairs.jsonl. Rescored: pending repairs 0.
- Spend (Batch prices $1.25/$7.50 per 1M in/out): main $4.464, pilot $0.033, repairs $0.026 = $4.52 total (cap $15).
- gpt-5.4 EX: B0 54.3, B2NH@10 52.7 (-1.6, p=0.036), B3NH@10 53.3 (-1.0 vs B0, CI [-2.5,+0.4], p=0.22), oracle 57.4 (+3.1). B3 vs B2 +0.6 (6 vs 0, p=0.031).
- Sonnet EX: B0 54.7, B2NH 52.7, B3NH 53.1 (-1.6 vs B0, p=0.033), oracle 58.3.
- gpt-5.4 minus Sonnet: B0 -0.4 (p=0.64), B2 0.0 (p=1.0), B3 +0.2 (p=0.87), oracle -0.9 (p=0.18).
- Paper: new paragraph "Second commercial model (gpt-5.4)" in Sec. 5.9; abstract/intro/conclusion/threats/artifact updated (four models); removed Discussion "Systems boundary vs. model capacity" paragraph and 2 blank lines in appendix prompt listing to fit. PDF DRL_PVLDB_v20_draft_gpt54.pdf: 13 pp, 11.952 counted. Built on Mac mini (box TeX lacks scalable fonts).
- Artifact: commit 2d35060 prepared in /tmp/drl-artifact-clone on box; bundle at Mac mini ~/research/drl-gpt54/drl-gpt54.bundle and Mac clone ~/research/drl-pvldb-artifact (fast-forward from 240885d). NOT pushed.

## Dec 13 ~21:20 ET: reposition as EA&B measurement paper (free fixes)
- Title now "When Does Schema Routing Help NL2SQL? A Paired Measurement over Large OLTP and Merged Catalogs [Experiment, Analysis & Benchmark]" (CFP: EA&B tag required in paper AND CMT title; single-blind -> names stay; EA&B needs full repro package link at initial submission; deadline 1st of month 5 PM PT; abstract mandatory by 25th). CFP gives no abstract word cap; abstract now 257 words (ABSTRACT_CMT_v4.txt).
- Abstract/intro/contributions/conclusion rewritten negative-first; "statistically indistinguishable" claims replaced by TOST results; new Sec. "Equivalence tests" (scripts/tost_equivalence.py -> results/tost_equivalence.json).
- JAR-style baseline (reimplementation, greedy, scripts/bird_xl_jar.py): BIRD-XL covering 80.6%, recall 86.0%, 405 ctx tokens. Generation RUNNING on Mac mini ~/research/drl-dense/jar_queue.sh (7B then 14B -> results_q7_jr.jsonl / results_q14_jr.jsonl, .done markers). Score: python3 scripts/bird_xl.py score --tag jr --results <file> --out results/bird_xl/scored_<m>_jr ; then pair with scored_<m> (same i, B0/DRLD) for McNemar. Paper currently says EX "not yet measured".
- Measurement Lessons compressed to one paragraph; corrections table removed. Plan-gate bullet removed from intro.
- Box was replaced again: reinstalled TeX Live via apt. PDF DRL_PVLDB_v20_draft_eab.pdf: 13 pp, 11.971 counted, 0 overfull, 0 undefined.
- NOT done: CRUSH4SQL-style and DBCopilot-style baselines; repeated sampled draws. Mac mini: deleted pre-approved ~/projects/llm_engineering (2.3 GB); pulled bge-m3 (digest 790764642607, same as stored embeddings).

## Dec 13 ~21:45 ET
- 14B was never started: the queue was killed, because 14B (~9 GB) plus the fin-app's qwen2.5:7b (5.5 GB) exceed 11.3 GiB GPU memory. The fin-app model (same model as our 7B) was never evicted; only blob 2bada8a74506 has been loaded since Dec 10.
- The JAR-style 7B run was stopped at 341/500 by my disk watchdog (Mac free disk 216 MB, swap 5.25 GB). Results: JAR 24.9 vs B0 16.1 (p=0.0014), vs DENSE 26.4 (p=0.61), vs DRLD 23.5 (p=0.61). The runner is resumable.
- The execution failures are model errors, not a harness bug: prompts match DRLD's, and the errors are Spider/hallucinated tables and unquoted columns. DRLD's error rate is similar.
- queue_v2 was killed (CRUSH hallucination, embedding, CRUSH generation, seeded draws were not run).

## Dec 13 ~22:20 ET (Mac freed for DRL)
- Mac disk: 200 MB free -> 4.9 GB after deleting regenerable caches (pip 126.6 MB, npm 6.2 MB, Homebrew 209.9 MB, __pycache__ ~2 MB) and losslessly gzipping the raw pgbench logs in research/drl-mini/results/pgbench_mini{,5}/logs (7.49 GB -> 1.99 GB; originals replaced by .gz, all verified with gzip -t). The deletion list is in ~/research/drl-dense/deletions_dec13.log. Free disk later fell to ~0.8 GB again as macOS swap grew to 9.6/10.5 GB (llama-server ~10 GB resident).
- Postgres on 55432 was not running (nothing listening, no ~/research/pg16); nothing to stop.
- JAR-style 7B, full 500: EX 22.8 (B0 13.2, +9.6, p=9.7e-6; vs DENSE 22.8 p=1.0; vs DRLD 22.4 p=0.92). 260 exec errors (DRLD 47.0%, similar).
- CRUSH-style retrieval (7B hallucination of schema, 1,203 segments embedded by bge-m3, greedy k=10): covering 74.4%, recall 84.4%, ctx 415.6 tokens. 7B generation started 22:18 ET (results_q7_cr.jsonl, ETA ~23:05 ET; watchdog stops runners if free disk < 512 MB).
- Seeded draws NOT started (~4.2 h, needs 32k context reload and more swap).

## Dec 13 ~23:55 ET (gpt-5.4 BIRD-XL run, approved pt305u)
- 2,500 gpt-5.4 Batch requests (B0, B2NH, DENSE, HYB, DRLD x 500; effort none; same prompts as the 7B runs). Main 2,000-request batch hit the known straggler (1,997/2,000 for 25 min), was cancelled; the 3 missing were resubmitted alone (b0 chunks: 10 x 50 requests). All 2,500 collected.
- Tokens: 12.00M input (10.58M cached = 88%), 0.19M output. Estimated cost $4.48 (cached input at $0.125/M, input $1.25/M, output $7.50/M); upper bound $9.77 if cached input were billed at half price. Cap $16 never approached. Billing page not checked.
- gpt-5.4 EX: B0 53.2 [48.8,57.5], B2NH 38.2, DENSE 47.0, HYB 43.4, DRLD 46.2. Every retriever below B0 (-15.0, -6.2, -9.8, -7.0; p=2e-10, 0.0024, 5.6e-6, 0.00056). DRLD vs DENSE -0.8 p=0.72. Covered questions: DRLD 56.0 vs B0 54.8; uncovered 7.8 vs 47.1.
- CRUSH-style 7B: EX 24.0 (B0 13.2, +10.8 p=5.4e-7; vs DENSE +1.2 p=0.36; vs DRLD +1.6 p=0.42); covering 74.4, recall 84.4.
- Paper rewritten: BIRD-XL headline is now mixed (helps Qwen through dense retrieval, hurts gpt-5.4). 11.977 counted pages. ABSTRACT_CMT_v5.txt.
- Scripts: scripts/gpt54_xl_convert.py, scripts/bird_xl_gpt_stats.py; Mac: ~/research/drl-gpt54/xl_driver.py, gpt54_xl/.

## Dec 14 01:40 ET (seeded draws, approved pt308u)
- Mac: queue_draws.sh (B0 + DRLD, 1000 requests/seed, T=0.7, seeds 1-3, num_ctx 24576 [max B0 prompt 21,880 Qwen tokens + 1,024 out], model qwen2.5:7b-instruct = fin-app model). Started 00:00. Seed 1 done 01:2x (draws_s1.done), seed 2 at 224/1000 at 01:40 (ETA ~02:55), seed 3 after (ETA ~04:25).
- Seed 1 copied to box results/bird_xl/results_q7_draws_s1.jsonl; scoring -> results/bird_xl/scored_q7_draws_s1. Then: python3 scripts/bird_xl_draws_stats.py results/bird_xl/scored_q7/records.jsonl results/bird_xl/scored_q7_draws_s*/records.jsonl
- 02:0x ET: seed 1 scored (T=0.7): B0 11.6% (58/500), DRLD 22.0% (110/500) [T=0 run: 13.2 / 22.4]. Records: results/bird_xl/scored_q7_draws_s1/records.jsonl.

## Dec 14 ~05:40 ET (draws finished; RH-6 wake)
- Mac queue_draws.sh finished 03:56 (draws_s1/2/3.done, 3 x 1000 results; nothing restarted; watchdog never fired after 21:23 Dec 13; fin-app model untouched).
- Scored (7B, BIRD-XL, T=0.7, num_ctx 24576): B0 11.6/12.2/11.8, DRLD 22.0/21.2/21.6 (seeds 1-3); with T=0 run 13.2/22.4: B0 12.2 +/- 0.7 (SD), DRLD 21.8 +/- 0.5. Paired gain +10.4/+9.0/+9.8 (+9.2 at T=0): mean +9.6, SD 0.6, all McNemar p<=2.8e-5. results/bird_xl/draws_stats_q7.json.
- Paper: variance added to the equivalence-test subsection; Internal-validity sentence updated; Discussion trimmed (2 sentences) to stay within 12 pages. PDF 13 pp, 11.971 counted, 0 overfull, 0 undefined.
- Strict score 7/10 (gaps: single run for gpt-5.4/Sonnet/14B; baselines are reimplementations and 7B-only; commercial draws not repeated; no real deployment; no code release check done for EA&B package link).
