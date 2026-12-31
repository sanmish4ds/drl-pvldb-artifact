# Partial offline reproduction of PVLDB Table 5

Prepared from the frozen suite records and the recovered B0+checks replay in this repository. No model calls.

```sh
python3 scripts/table5_reproduce.py --output results/table5/table5.json
```

`--repo` defaults to the repository that contains the script. Requires Python 3 and NumPy.

The comparison is routed hint-free B3 at `k=10` minus B0+checks on the 1,000-question suite, for Claude, gpt-5.4, Qwen2.5-14B, and Qwen2.5-7B.

A rerun of `scripts/table5_reproduce.py` on this checkout reproduced `table5.json`. Against the December 25 paper, the printed Table 5 values match at the paper's rounding:

| Model | gap | McNemar | schema sign-flip | equivalent at ±2 | equivalent at ±3 |
|---|---:|---:|---:|---|---|
| Claude | −2.2 | 0.002 | 0.19 | no / no | no / no |
| gpt-5.4 | −1.6 | 0.033 | 0.16 | no / no | yes / yes |
| Qwen2.5-14B | −0.9 | 0.47 | 0.78 | no / no | yes / no |
| Qwen2.5-7B | −0.1 | 1.0 | 1.0 | yes / yes | yes / yes |

Equivalent columns are question rule / schema rule. Qwen2.5-14B's exact McNemar p-value is 0.47085, which the paper prints as 0.47.

Holm-adjusted p-values are not in `table5.json`. See `holm_status.md`. The paper states a family of 31 tests on the suite and BIRD dev, and it does not list those 31 tests. The frozen files support more comparisons than 31, so the family cannot be reconstructed without choosing which tests to drop. No such choice was made, and the published Holm values 0.042, 0.47, 1.0, and 1.0 are not reproduced here.
