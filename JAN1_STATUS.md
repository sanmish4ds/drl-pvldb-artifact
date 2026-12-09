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
