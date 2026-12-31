# Recovered B0+checks responses for the December 25, 2026 PVLDB paper

These files were recovered on December 30, 2026 from remaining temporary replay files.
They fill the first missing group in the artifact audit: B0+checks on the 1,000-question suite.

- `raw/` contains the recovered responses unchanged. First attempts are re-keyed as `<prefix><qid>__B2`, and repair responses as `<prefix><qid>__B3__r1`. Prefixes: Claude `b0r_`, gpt-5.4 `g54b0r_`, Qwen2.5-14B `q14b0r_`, Qwen2.5-7B `q7b0r_`.
- The Qwen files also contain first-attempt BIRD responses from the original combined files. The replay below scores only the 1,000 suite questions.
- `scored/` contains an offline replay on PostgreSQL 17. In this replay, B2 means plain B0 (full catalog), and B3 means B0+checks (full catalog with admission and one repair).
- No model calls were made.

| Model | Replayed B0+checks EX (%) | Paper (%) |
|---|---:|---:|
| Claude Sonnet 5.5 | 55.3 | 55.3 |
| gpt-5.4 | 54.9 | 54.9 |
| Qwen2.5-14B | 48.2 | 48.2 |
| Qwen2.5-7B | 48.4 | 48.4 |

One Qwen2.5-7B question, `t1a-0217`, timed out in this replay, including its gold query, and is marked pending. Its checked first attempt also timed out. The aggregate accuracy still matches the paper.

Run from any directory against a checkout of drl-pvldb-artifact with the suite PostgreSQL databases available:

```sh
PGPORT=5439 python3 replay.py --repo /path/to/drl-pvldb-artifact
```

This package does not restore the other missing result groups in AUDIT.md. Table 5 gaps, McNemar, schema tests, and TOST are recomputed separately by `scripts/table5_reproduce.py`. The Holm-adjusted p-values are still not reproduced.
