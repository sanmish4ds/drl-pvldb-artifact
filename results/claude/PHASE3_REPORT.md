# Phase 3: claude-sonnet-5-5 paid batch run (Nov 20, 2026)

Approved by Sanjay at 6:50 AM EST; credits added and repairs approved at 7:36 AM EST. Cap $62.59 cumulative. **Actual spend: $13.6614.**

| Batch | ID | Requests | Input tok | Output tok | Cost |
|---|---|---|---|---|---|
| Pilot | msgbatch_01KgGhMALGxtWQbqp7UGD2bg | 20/20 ok | 18,243 | 1,917 | $0.0278 |
| Suite (7 setups) | msgbatch_01A63ZAo4jNmEH73ycvuMr8A | 6000/6000 ok | 5,644,656 | 618,426 | $8.7368 |
| BIRD dev B0/B2/oracle | msgbatch_01Nb9NSMKvPBTt4HyGknh2Pz | 4602/4602 ok | 2,474,598 | 473,220 | $4.8407 |
| B3 repair turn | msgbatch_014jDaB3DLJwewL6qoM9CG5B | 39/39 ok | 28,774 | 5,464 | $0.0561 |

The first repair submission (7:14 AM EST) failed with HTTP 400 (credit balance too low); it was resubmitted after the top-up.
Raw responses are in results/claude/raw/ (read-only, sha256 in raw.sha256). The repair raw file sha256 is 3e9d38dc…68d6, and the requests sha256 is 2c79c071…e61c.

## Suite (PG 17.12, n=1000, tie-tolerant EX)
B0 .547 | B1 .574 | LEX .480 | B2 .466 | B2NH .508 | ORACLE .583 | B3 (1 repair) .474 [.443,.505]

B3 final outcomes: 474 correct, 525 delivered incorrect, 1 rejected, 0 exec errors, 0 unparseable.

Repair turn (39 sent: 19 exec errors, 13 abstentions/unparseable, 7 admission rejects):
- 8 are now correct (7 exec errors, 1 abstention);
- 30 now execute but are wrong (12 exec errors, 11 abstentions, 7 rejects);
- 1 was rejected again (t2a-0099, unknown column).

Paired comparisons:
- B3 vs B2: +0.8 [0.3,1.4], 8 vs 0 discordant, McNemar p=0.0078.
- B3 vs B0: -7.3 [-9.2,-5.4], 86 vs 13 discordant, p=2.3e-14.

Other comparisons are unchanged; see paired_stats.json.

## BIRD dev (n=1532, excluding 2 gold errors)
B0 .654 | B2 .626 | ORACLE .670 (B2 vs B0 -2.8, p=2e-5; ORACLE vs B0 +1.6, p=0.015)

Scores: paired_pg_final/ (final), paired_pg_round1/ (first attempt), bird/. Stats: paired_stats.json (built from paired_pg_final).

## Follow-up: router cap k=10 (approved 8:32 AM EST Nov 20; cap $6). Actual spend: $3.9569; cumulative $17.6183.
| Batch | ID | Requests | Input tok | Output tok | Cost |
|---|---|---|---|---|---|
| k10 pilot | msgbatch_01BXAwQW9ymXqbo2P7ZdGec8 | 20/20 ok | 12,049 | 1,873 | $0.0214 |
| k10 suite B2+B2NH, BIRD B2 | msgbatch_01PWf2pYV5PTBRcgypRGgCaT | 3514/3514 ok | 2,089,325 | 362,770 | $3.9032 |
| k10 B3 repair turn | msgbatch_01X8rL3eLNFApTuW2tFPC7KU | 21/21 ok | 17,366 | 2,998 | $0.0324 |
Pilot projection before the main submit: $3.77. Requests were built by scripts/build_k10_requests.py (which first reproduces the submitted k=5 requests byte for byte) and submitted from the Mac mini with scripts/mac/anthropic_batch_client.py under the uv Python 3.12.
Suite k=10: B2 .486, B2NH .527, B3 .493 (B2NH@10 vs B0 -2.0 [-3.3,-0.7], 13 vs 33, p=.0045). BIRD B2@10 .634 (vs B0 -2.0, p=.0012; vs k=5 +0.8, p=.17).
Scores: k10/paired_pg, k10/bird. Stats: k10/k10_stats.json.

## Follow-up: hint-free B3 at k=10 (approved 9:43 AM EST Nov 20; cap $0.25). Actual spend: $0.0236; cumulative $17.6419.
| k10 hint-free B3 repair turn | msgbatch_01BmxLAh9DEF962Vin3cm6kh | 18/18 ok | 12,233 | 2,283 | $0.0236 |
First attempts = frozen B2NH@10 responses (replay reproduces B2NH@10 EX .527 exactly). Admission rejected 2 (t1a-0078, t1a-0134), both wrong in B2NH@10.
B3NH@10 EX .531 [.500,.562], exec 100%; vs B0 -1.6 [-3.0,-0.2], 17 vs 33, p=.033; vs B2NH@10 +0.4 (4 vs 0, p=.125); vs B3@10 +3.8 (56 vs 18, p=1.1e-5).
BIRD B3 not run: BIRD scoring (score_bird.py, SQLite) has no admission/repair path, so it is not the same code path.
Scripts: score_b3nh_k10.py, b3nh_stats.py. Results: k10/b3nh_pg, k10/b3nh_stats.json.
