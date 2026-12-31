# Holm correction for Table 5: not reconstructed

The December 25 paper says the Holm correction "covers the tests of a routed, retrieved, or checked condition against the full catalog, or against B0+checks. These are 31 tests on the suite and BIRD dev." Table 5 then prints Holm-adjusted McNemar p-values of 0.042, 0.47, 1.0, and 1.0 for the four equal-checks gaps.

This repository does not contain that list of 31 tests. The paper text does not name them either.

A census of frozen suite and BIRD-dev comparisons that fit the stated rule is larger than 31. It includes, among others:

- Claude suite conditions against plain B0, including B1-hint, whose Holm p-value 0.28 is quoted in the paper
- Claude `k=10` routed conditions against plain B0
- gpt-5.4 suite B2NH and B3NH against plain B0
- Qwen2.5-14B and Qwen2.5-7B suite routers and dense, hybrid, and DRL-over-dense retrievers, with and without admission
- the four Table 5 comparisons of routed B3 against B0+checks
- B0+checks against plain B0
- BIRD-dev router tests for Claude and both Qwen models

Several of those files are present, so the raw McNemar p-values can be computed. Dropping tests until the family has 31 members would be a choice made after seeing the data. That choice was not made, and no Holm-adjusted p-value was written into `table5.json`.

The four uncorrected Table 5 McNemar p-values are reproduced in `table5.json`. Their Holm adjustment still depends on the other members of the 31-test family.
