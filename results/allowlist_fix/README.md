# Allowlist normalization fix (Nov 21, 2026)
Bug: admission compared sqlglot's normalized sql_name() with the user-facing allowlist, so allowlisted
functions that sqlglot renames were rejected (postgres DATE_TRUNC->TIMESTAMP_TRUNC, TO_DATE->STR_TO_DATE,
TO_TIMESTAMP->STR_TO_TIME/UNIX_TO_TIME; mysql DATE->TS_OR_DS_TO_DATE; sqlite STRFTIME(fmt) wrapper TS_OR_DS_TO_TIMESTAMP).
Fix: src/drl/admission.py admits a Func node if its expression class is one an allowlisted name parses to in
the dialect (derived by probing, cached); rejection messages use the dialect spelling. Pre-fix copy:
src/drl/admission.py.pre_allowlist.bak. Tests: tests/test_admission.py (181 passed).
Rescored from the same frozen raw outputs (no model calls): claude_k5, claude_k10, claude_b3nh10, q14.
Diffs: scripts/allowlist_diff.py. Claude: 0 records changed in any setup. Qwen B3NH: t3a-0379 now admitted
(correct, no repair); t1a-0229 still rejected (GENERATE_SERIES is not allowlisted: policy); EX 47.2->47.3.
Stats: q14_stats.json (Q14_SUITE/Q14_OUT env vars on scripts/q14_stats.py). Pending repairs: 0 for all runs.
