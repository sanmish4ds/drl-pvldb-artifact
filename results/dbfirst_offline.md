# Table 9 database-selection metrics, offline recomputation

`scripts/dbfirst_offline.py` recomputes the database-selection columns of Table 9 in the December 25, 2026 paper for the same 500 BIRD-XL questions. It uses the pickers already defined in `scripts/bird_xl_followup.py`.

Download BIRD dev metadata as documented in `results/fig2_bird_xl.md`, then run from the repository root:

```bash
python3 scripts/dbfirst_offline.py
```

| Condition | Right database | Mean tables |
|---|---|---|
| DB-dense | 334/500 = 66.8% | 7.386 (paper 7.4) |
| DB-keyword | 277/500 = 55.4% | 6.776 (paper 6.8) |
| DB-gold | 500/500 = 100% | 7.160 (paper 7.2) |

All six values match the December 25 paper at its printed precision. No model was called.

This is a new offline recomputation, not the original run output. Table 9 remains partial: the 14B and 7B execution accuracies, the right-versus-wrong database accuracy split, and the check-and-repair results still require the missing model responses.
