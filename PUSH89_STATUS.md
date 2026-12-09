# PUSH89 status (8-9 strict-score push) — checkpoint, updated after every step
Last update: 2026-11-24 13:10 EST

## Done
- Audit sheet: audit/plan_audit_sheet.csv (blind, 100 items: 50 flagged/50 passed), hidden key audit/plan_audit_key.csv,
  audit/README.md, scripts/score_plan_audit.py (refuses until all labelled). Audit numbers stay PENDING (Sanjay labels).
- BIRD-XL requests built (951-table merged BIRD+Spider catalog, 500 q x B0/B2NH/DENSE/HYB/DRLD): results/bird_xl/requests_{q14,q7}_xl.jsonl
  (copied to MacBook / mini ~/research/drl-dense/, md5-verified). Offline coverage: B2NH 60.4, DENSE 71.6, HYB 70.0, DRLD 79.6.
- MacBook PG16.11 (arm64) cluster ~/research/drl-pg/pgdata port 55433 with the six suite DBs restored; uv venv py3.12 ~/research/venvs/drl;
  code ~/research/drl-mbp.
- pgbench waiters launched (start automatically when run_dense_queue.sh exits): MacBook run_pgbench_after_queue.sh -> results/pgbench_mbp5,
  mini -> results/pgbench_mini5 (5 repeats, c=8,32,64, max-load 3).
- Paper: backups main.tex.pre_reframe.bak, .pre_intro.bak; cut tab:context and fig:ex-tier; new intro "What we find"+contributions
  (placeholder line %DENSEBULLET to fill). Counted pages 11.83.
- DENSE repairs done (q14 85, q7 132). Partial stats (DENSE complete):
  14B: DENSE@10 46.4 (vs B0 -0.1 p=1; vs B2NH +0.4 p=.79); DENSE+B3 48.0 (vs B0 +1.5 p=.16; vs B3NH +0.7 p=.58; vs DENSE +1.6 p=3.1e-5)
  7B:  DENSE@10 45.9 (vs B0 -1.0 p=.29; vs B2NH -0.3 p=.84); DENSE+B3 47.3 (vs B0 +0.4 p=.73; vs B3NH -1.0 p=.35; vs DENSE +1.4 p=1.2e-4)
  ctx tokens DENSE 218 vs DRL 172; cov 93.3 vs 89.3.

- Cross-host check DONE: 198/200 7B responses byte-identical mini vs MacBook (results/dense/xhost_q7.json).
- Paper: cut tab:category (backup main.tex.pre_cutcat.bak); counted 11.70 pages.

## Running
- HYB repairs DONE both (box: results/dense/results_{q14,q7}_repairs_h.jsonl). BEAVER retried 20:05: still 403.
- q14: dense main + all repairs (d 85, h 105, f 96) DONE; final scoring running on box -> results/dense/scored_q14, dense_stats_q14.{json,txt}. MacBook XL 14B STARTED ~20:31 (.ready touched; results_q14_xl.jsonl). q7 main DONE 20:37; DRLD repairs (119) running on mini as bash chain, auto-touches requests_q7_xl.jsonl.ready (XL 7B then starts). Then rescore q7 with results_q7_repairs_f.jsonl. 14B FINAL: dense_stats_q14.txt.
- MacBook (fcaca4d3): run_dense_queue.sh pid 22921 (ollama_runner 22928) q14 dense HYB/DRLD part; then waits for requests_q14_xl.jsonl.ready
  (DO NOT create .ready until HYB/DRLD repairs done). pgbench waiter pid 23446.
- Mini (ee1876be): run_dense_queue.sh pid 37125 (runner 37129) q7; pgbench waiter pid 37524.

## Partial HYB (no repairs yet)
14B HYB@10 45.8 (vs B0 -0.7 p=.55; vs B2NH -0.2 p=.93), ctx 213, cov 89.9; 7B HYB@10 45.8 (vs B0 -1.1 p=.28; vs B2NH -0.4 p=.77)

## Next
1. When dense queues hit 3000: copy results_*_dense.jsonl -> box results/dense/, score (dense_baselines.py score --tag T --results <dense> <repairs_d> --out results/dense/scored_T),
   extract pending h/f repairs, run on Macs (background), rescore, dense_stats.py T.
2. Mini: also run results/dense/requests_q7_xhost.jsonl (200 cross-host determinism check) before touching .ready.
3. touch requests_T_xl.jsonl.ready -> XL runs; score with bird_xl.py score.
3b. Scripts ready: scripts/dense_table.py (LaTeX rows), scripts/bird_xl_stats.py <tag> <records>. Abstract draft: ABSTRACT_CMT_v2.draft.txt (237 words, TBD sentence).
4. Paper: dense subsection+table, fill %DENSEBULLET, abstract, conclusion; ABSTRACT_CMT_v2.txt; count pages (scripts/count_pages.py paper/main.pdf).
5. BEAVER: still HTTP 403 (gated) at 18:10 — Sanjay must request access on beaver-query and beaver-table HF pages.

## FINAL 14B dense stats (results/dense/dense_stats_q14.txt) / 7B interim (DRLD+B3 awaiting 119 repairs)
14B: DENSE 46.4 / +B3 48.0 ; HYB 45.8 / +B3 47.3 ; DRLD 45.6 / +B3 47.4 ; B0 46.5 ; B2NH 46.0 / B3NH 47.3. B3 gain on every retriever +1.5..+1.8 (p<=6e-5)
7B : DENSE 45.9 / +B3 47.3 ; HYB 45.8 / +B3 47.3 ; DRLD 47.1 / +B3 pending ; B0 46.9 ; B2NH 46.2 / B3NH 48.3
cov: DRL 89.3 (172 tok) DENSE 93.3 (218) HYB 89.9 (213) DRLD 95.6 (220), join-safe DRLD 93.0
- 20:56 paper: backup main.tex.pre_dense.bak; %DENSEBULLET filled; conclusion rewritten; paper/dense_section_draft.tex ready (needs @@ROWS@@ etc from final 7B)
- 20:53 q7 DRLD repairs done; mini XL 7B STARTED 20:51 (results_q7_xl.jsonl). Final q7 rescoring running on box -> dense_stats_q7.{json,txt}
- 20:58 BEAVER: beaver-query 4 parquets downloaded to data/beaver/ (200). beaver-table still 403 (retry occasionally).
- 20:57 BEAVER queries summarized results/beaver/query_summary.json; pipeline = bash scripts/beaver_fetch.sh (needs t_*.parquet from beaver-table, still 403). pyarrow installed on box.
- 20:58 paper: dense subsection+tab:dense inserted (sec:eval-dense), abstract replaced by v2 text, intro example + context para + legacy para trimmed, tab:byschema removed, discussion updated, BEAVER pend updated. Backups pre_densesec/pre_trim1-3/pre_abs. Counted 11.92 pages, 0 errors. ABSTRACT_CMT_v2.txt written (243 words).
- 21:00 paper: BIRD-XL paragraph with offline coverage + PENDING EX marker added (backup pre_xl); trims in BIRD/discussion/cap paragraph. Counted 11.924 pages, 0 errors. Snapshot DRL_PVLDB_v20_draft_push89.pdf. NEXT: monitor XL, score partial routers, strict re-score, report.

## Strict re-score (21:00): 6/10 (was 5). Up: retriever baselines w/ paired stats, retriever-agnostic admission+repair gain, honest reframe, cross-host check.
Still capping: Claude B3NH -1.6 (p=.03); open-weight wins vs B0 not significant; router not better than dense in EX; BIRD-XL EX, BEAVER, manual audit, 2-host pgbench all PENDING.
## Running (20:59): MacBook XL 14B 280/2500 (ETA routers ~23:30, B0 after; total ~3-6h) -> then pgbench_mbp5 auto. Mini XL 7B 70/2500 (ETA ~1:00) -> then pgbench_mini5 auto.

## BEAVER (started 21:03)
- beaver_fetch.sh OK (all q_/t_ parquets + beaver_db.zip 262MB). Lexical recall run (k=5, NO FK graph): results/router_recall_beaver.json
  n=7857 (dw 5787, nova 1053, neutron 1017): all-gold recall DRL 1.3%, LEX@budget 2.3%; mean table recall 21.6% vs 31.1%. full schema 5,966 tok.
- Finding: dumps declare FKs for neutron (163 REFERENCES lines), dw none; nova TBD (2GB dump). Plan: extract declared FKs -> rerun recall at k=5/10 + dense/hybrid/DRLD on a sample.
- EX plan: load dw + neutron dumps into box MariaDB 11.8 (nova 2GB skipped unless cheap); sample dw_real(121 real Qs) + neutron sample; B0/DRL/DENSE/HYB/DRLD + admission/repair; LLM runs queued AFTER BIRD-XL on each Mac; pgbench waiters to be re-chained after BEAVER.
- 21:12 declared FKs extracted (scripts/beaver_fks.py -> data/beaver/fks.json): dw 0, nova 24, neutron 160. router_recall.py now uses them (backup .pre_beaverfk.bak; RR_K env).
- BEAVER RECALL (question only, n=7857, declared FKs): k=5 DRL all-gold 3.8% (mean table recall 28.5%, 287 tok) vs LEX@budget 3.4% (33.8%), p=.064;
  k=10 DRL 5.8% (30.3%, 316 tok, 4.4 tables avg) vs LEX 5.2% (35.9%), p=.055. Full schema 5,966 tok. => lexical routing essentially fails on BEAVER.
- MariaDB load of dw+neutron dumps running in background (data/beaver/db/load_*.log).
- 21:12 BEAVER EX infra: dedicated MariaDB 11.8 at /workspace/beaver-mariadb (port 3407, socket, lower_case_table_names=1; system MariaDB restored: dw/neutron + drl_beaver dropped). Loading dw+neutron. scripts/beaver_eval.py (sample/embedin/recall/build/score). Embedding inputs written (tables+all questions).
- 21:17 BEAVER sample: 287 Qs (dw_real 108 real, neutron 90, dw synthetic 89; seed 2028); 53 skipped because gold fails on MariaDB (ROLLUP+ORDER BY, window frames, GROUPING()). results/beaver/sample.json. Embeddings bge-m3 on MacBook (beaver_embeddings.jsonl).
- 21:22 BEAVER requests built: results/beaver/requests_{q14,q7}.jsonl (1435 each = 287 x B0/B2NH/DENSE/HYB/DRLD; max ctx 8,246 tok),
  sample coverage@10 (q+evidence): DRL 27/287 (9.4%), DENSE 82 (28.6%), HYB 94 (32.8%), DRLD 95 (33.1%).
- Old pgbench waiters KILLED and replaced by ~/research/drl-dense/run_beaver_then_pgbench.sh on both Macs
  (MacBook pid 31460, mini pid 44882): wait XL queue -> BEAVER r1 -> touch beaver_r1.done -> wait (<=3h) for repairs_T_beaver.jsonl
  from box -> run -> beaver_repairs.done -> pgbench 5 repeats. Logs ~/research/logs/beaver_pgbench_{mbp,mini}.log
- BOX TODO when beaver_r1.done: copy results_T_beaver.jsonl -> score (beaver_eval.py score --tag T --results ... --out results/beaver/scored_T)
  -> copy scored_T/pending_repairs.jsonl to Mac as repairs_T_beaver.jsonl -> later rescore with repairs.
- 21:25 BEAVER RECALL with dense (results/beaver/recall_all.json; question only, k=10, n=7857):
  all-gold DRL 5.8% (mean recall 30.3%, 390 tok, ~4.4 tables), DENSE 28.5% (69.9%, 1,474 tok), HYB 34.6% (73.3%, 1,068), DRLD 35.8% (73.4%, 1,432)
  by split all-gold DRL/DENSE/HYB/DRLD: dw 1.1/24.3/34.7/24.3 ; nova 21.7/43.9/44.3/90.8 ; neutron 15.6/36.4/24.5/44.2

## 21:25 EST — paper back within 12 pages
- main.tex trimmed → counted 11.988 pp, 0 errors, 0 undefined refs (backups .post_trim5/.post_trim6). Snapshot DRL_PVLDB_v20_draft_push89.pdf refreshed.
- Cuts: conclusion closing sentence; "Operational vs confirmed divergence" discussion para; cross-model legacy para (folded one clause into sanitizer lesson); scale-para detail; "Three practices" wording.
- Honesty fixes: B3 gain "1.3–2.1 for the open-weight models (0.4 for claude)"; token saving vs dense/hybrid "about 20%" (172 vs 213–220).
- ABSTRACT_CMT_v2.txt: 250 words, now includes BEAVER 5.8% vs 35.8%; paper abstract synced. (ABSTRACT_CMT.txt untouched.)
- Macs 21:21: MBP XL q14 592/2500 (~11.8/min → done ~00:05); mini XL q7 296/2500 (~10/min → ~01:00). BEAVER chains (31460, 44882) waiting behind XL as designed. BEAVER r1 ETA ~02:00–03:30, repairs after, then pgbench.
- Strict score now: 6.5/10.

## 08:45 EST Nov 23 (routine run)
- BIRD-XL DONE both (MBP 14B finished 23:39, mini 7B 00:03). Scored on box: results/bird_xl/scored_{q14,q7}/records.jsonl, xl_stats_{q14,q7}.json (round 1 only, no admission/repair).
  14B EX B0 19.6 | B2NH 22.2 | DENSE 28.4 | HYB 24.8 | DRLD 29.8 ; 7B 13.2 | 20.6 | 22.8 | 20.8 | 22.4.
  vs B0 14B: B2NH +2.6 p=.29, DENSE +8.8 p=1e-4, HYB +5.2 p=.03, DRLD +10.2 p=7e-6; 7B all +7.4..+9.6 p<=3e-4. DRLD vs DENSE 14B +1.4 p=.52, 7B -0.4 p=.91. DENSE vs B2NH 14B +6.2 p=.005, 7B +2.2 p=.34.
- BEAVER r1 DONE both (MBP 05:24, mini 06:40). Scored: results/beaver/scored_{q14,q7}. EX (no adm / +B3 adm only):
  14B B0 1.7/1.0 B2NH 3.5/3.1 DENSE 3.5/2.8 HYB 4.2/2.8 DRLD 4.9/3.8 ; 7B B0 1.4/1.0 B2NH 2.1/2.1 DENSE 1.7/1.0 HYB 0.3/0.3 DRLD 1.7/1.4.
  exec errors 57-86% (mostly MariaDB 1054 unknown column), admission rejects 53-61%.
- Repairs: repairs_q7_beaver.jsonl (1270) pushed to mini 08:20 -> running (ETA ~14:15), then pgbench_mini5 auto.
  MacBook went OFFLINE ~08:12 before repairs_q14_beaver.jsonl (1112, box: results/beaver/scored_q14/pending_repairs.jsonl) could be copied; its chain wait expires ~08:25,
  so it will skip BEAVER repairs and start pgbench_mbp5 when it's back/awake. NEXT RUN: if MBP online, copy pending_repairs -> run separately AFTER pgbench finishes
  (python3 ollama_runner.py repairs_q14_beaver.jsonl results_q14_beaver_repairs.jsonl --model qwen2.5:14b-instruct), never concurrently with pgbench.
- Paper: backup main.tex.pre_xlbeaver.bak; BIRD-XL PENDING filled; BEAVER PENDING filled with round-1 EX + remaining \pend{repair turn running}; trimmed BIRD-XL offline clause.
  Counted 11.988 pp, 0 errors, 0 undefined refs. Snapshot refreshed. pgbench (sec 428/tab) still single-host 3 repeats (no \pend marker; update when pgbench_*5 land).
- Strict score: 6.5/10 (unchanged). Up: BIRD-XL shows bounded context beats 21.7k-token full catalog by up to +10 (sig). Down/caps: lexical DRL router weakest at scale; BEAVER EX at floor; repairs, 2-host pgbench, manual audit pending.

## 12:57 EST Nov 23 (routine run)
- MacBook Pro still OFFLINE (since ~08:12); 14B BEAVER repairs + pgbench_mbp5 not run. User already asked (08:45 report) to wake it.
- Mini: BEAVER 7B repairs 850/1270 (avg 19.5s, ETA ~15:15), chain 44882 alive -> pgbench_mini5 auto after. Nothing new to score; paper unchanged. Score 6.5/10 unchanged.
## 18:08 EST Nov 23 (routine run)
- Mini BEAVER 7B repairs DONE 14:54 (1270). Copied -> box results/beaver/results_q7_beaver_repairs.jsonl; rescored -> results/beaver/scored_q7_rep (0 pending).
  7B EX round1 / +B3 with repair (n=287): B0 1.4/1.4 B2NH 2.1/2.4 DENSE 1.7/1.4 HYB 0.3/0.3 DRLD 1.7/2.1 (correct counts 4/4,6/7,5/4,1/1,5/6). exec errors after repair 68-101, rejected 123-154.
- Paper: backup main.tex.pre_beaver7rep.bak; BEAVER sentence now has 7B repair EX, \pend{repair} left for 14B. Counted 11.988 pp, 0 errors. Snapshot refreshed.
- Mini pgbench_mini5 RUNNING (started ~14:55): 16/45 cells at 18:00 (c8 all 5 repeats done; c32 r0 gated done), ~10.3 min/cell -> ETA ~23:00. pid 74172.
- MacBook Pro STILL OFFLINE (since ~08:12): 14B BEAVER repairs (box results/beaver/scored_q14/pending_repairs.jsonl, 1112) and pgbench_mbp5 not run.
- Strict score 6.5/10 unchanged.

## 19:15 EST Nov 23 — MacBook Pro back online; sequential chain set up
- Found on MBP: chain 31460 (caffeinate -i -s 31462) already past its repairs wait (repairs skipped at 09:03, stale marker renamed to beaver_repairs.skipped_20261123_0903)
  and RUNNING pgbench_mbp5: pgbench_replay.py pid 50580 (started ~09:03), out ~/research/drl-mbp/results/pgbench_mbp5, log ~/research/logs/beaver_pgbench_mbp.log.
  22/45 cells done (c8 all 5 repeats; c32 r0,r1 all; c32 r2 ungated). Was in normal --max-load 3 wait at 19:14 (load falling 13→6.2). Not interrupted.
  CAVEAT: cell c32 r1 "none" spans 14:13→18:48 (Mac offline/asleep) — check its loadavg/tps before using.
  Postgres 16 on 55433 (pid 23018) up; Ollama serve (36844) up, no model loaded (correct: nothing concurrent).
- Copied box results/beaver/scored_q14/pending_repairs.jsonl → MBP ~/research/drl-dense/repairs_q14_beaver.jsonl: 1112 lines, md5 016da4d89267088981369b87e024074a (matches box).
- Launched waiter: ~/research/drl-dense/run_q14_repairs_after_pgbench.sh under `nohup caffeinate -dimsu` — bash pid 59667, caffeinate pid 59669,
  log ~/research/logs/beaver_q14_repairs_mbp.log. Waits until no pgbench_replay.py/pgbench process, THEN runs
  /usr/bin/python3 ollama_runner.py repairs_q14_beaver.jsonl results_q14_beaver_repairs.jsonl --model qwen2.5:14b-instruct (resumable),
  touches beaver_repairs.done only on exit 0, prints REPAIRS_DONE. caffeinate -dimsu assertions verified (also keeps Mac awake during pgbench).
- ORDER on MBP: pgbench_mbp5 (23 cells left, ~18 min/cell incl. load waits → ETA ~02:00 Nov 24) → 14B BEAVER repairs 1112 (r1 ran ~14 s/item; repairs ~15–25 s → ETA ~07:00–10:00 Nov 24).
- Mini: pgbench_mini5 pid 74172 (chain 44882) 19/45 cells at 19:12, in load wait; ETA ~02:00–03:00 Nov 24.
- No paper/abstract edits this step. Score 6.5/10 unchanged.

## 07:58 EST Nov 24 (routine run)
- Mini pgbench_mini5 DONE 01:03 (45 cells, all exits 0; chain finished, nothing running on mini). summary.json copied -> box results/pgbench_mini5/summary.json (logs 5.3G left on mini).
  5 repeats, means TPS: c8 none 7,813 / ungated 7,905 / gated 8,565 (paired p>=.53); c32 none 16,781 / ungated 15,794 (-5.9%, p=.39) / gated 14,223 (-15.2%, all 5 repeats lower, paired t p=.003), p99 20.9/24.7/26.9 ms.
  c64: 14/15 cells contended (load_before 19-32) -> NOT reported in paper. Gate rejects 42.3% at every c, ungated errors 60-92/cell.
- Paper: backup main.tex.pre_pgbench5.bak; tab:oltp now 5 repeats (mini), text rewritten (gate costs writer TPS at c=32, significant), \pend{MacBook Pro run incomplete} for 2nd host, limitations "five repeats", cut Linux-harness sentence. Counted 11.988 pp, 0 errors, 0 undefined. Snapshot refreshed.
- MacBook Pro OFFLINE again (not connected at 07:56): pgbench_mbp5 (was 22/45 at 19:15) and 14B BEAVER repairs (1112, waiter pid 59667) status unknown. NEXT: when online check ~/research/logs/beaver_pgbench_mbp.log and beaver_q14_repairs_mbp.log; copy pgbench_mbp5/summary.json + results_q14_beaver_repairs.jsonl; rescore beaver q14 (beaver_eval.py score with repairs -> scored_q14_rep); fill \pend{repair} and \pend{MacBook Pro run incomplete}.
- Strict score 6.5/10 unchanged (5-repeat writer study firmer but shows gate cost; 2nd host, 14B BEAVER repair, manual audit still pending).


## 13:10 EST Nov 24 (routine run) — ALL RUNS COLLECTED
- MacBook Pro online: pgbench_mbp5 DONE 23:29 Nov 23 (45 cells, exits 0); 14B BEAVER repairs DONE 04:14 Nov 24 (1112, exit 0). Copied -> box results/pgbench_mbp5/summary.json, results/beaver/results_q14_beaver_repairs.jsonl.
- BEAVER 14B rescored -> results/beaver/scored_q14_rep (log score_q14_rep.log, 0 pending). +B3 with repair EX B0 2.4 B2NH 4.5 DENSE 3.8 HYB 5.2 DRLD 4.9 (correct 7/13/11/15/14 of 287).
- MBP pgbench (5 rep): c8 none 7,000 / ungated 4,466 (-36.2%, p=1e-4, 5/5) / gated 6,232 (-11.0%, p=.015). c32 regime shift: r0-1 (before 14:13 interruption; r1 none spans 14:13->18:48) 6-9k TPS, r2-4 21-23k; stable r2-4 none 22,509 ungated 21,413 (-4.9%) gated 21,831 (-3.0%). c64 4/5 contended per condition -> not reported.
- Paper: backup main.tex.pre_mbp_beaver14.bak; BEAVER \pend{repair} filled; second-host sentence replaces \pend{MacBook Pro}; limitation "two hosts"; trims. Counted 11.988 pp, 0 errors, 0 undefined. Remaining \pend: manual plan audit (Sanjay), artifact tag. Snapshot refreshed.
- Strict score 6.5/10 unchanged. Routine deleted (all PUSH89 runs scored and in paper).

