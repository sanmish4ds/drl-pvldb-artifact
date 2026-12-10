#!/usr/bin/env bash
# Replay-score frozen gpt-5.4 responses on the scratch PG (scripts/setup_scratch_pg.sh must have run).
# usage: score_gpt54.sh raw1.jsonl raw2.jsonl ...   (raw OpenAI batch outputs: main chunks, then repairs)
set -euo pipefail
cd "$(dirname "$0")/.."; export PGHOST=127.0.0.1 PGPORT=5439 PGUSER=box
python3 scripts/gpt54_to_replay.py "$@" > results/gpt54/replay_all.jsonl
python3 scripts/score_paired_claude.py --results results/gpt54/replay_all.jsonl --setups B0 ORACLE --out results/gpt54/paired_pg | tail -3
python3 scripts/score_b3nh_k10.py --results results/gpt54/replay_all.jsonl --out results/gpt54/b3nh_pg | tail -40
