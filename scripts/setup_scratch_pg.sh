#!/usr/bin/env bash
# Build a private scratch PostgreSQL 17 cluster (trust auth, loopback only, port 5439) with the six suite databases,
# seeded deterministically (seed_engine rng_seed=100). Used to replay-score frozen model responses.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"; PGBIN=/usr/lib/postgresql/17/bin; D="${DRL_PGDATA:-/workspace/drl-pgdata}"
[ -d "$D" ] || $PGBIN/initdb -D "$D" -U box --auth=trust -E UTF8 >/dev/null
$PGBIN/pg_ctl -D "$D" -o "-p 5439 -k /tmp -c listen_addresses=127.0.0.1 -c fsync=off" -l "$D.log" start >/dev/null || true
sleep 3
cd "$ROOT/_import/schemas"
for row in $(grep -vE '^\s*(#|$)' manifest.tsv | awk -F'\t' '{print $3"|"tolower($4)}'); do
  f=${row%|*}; db=${row#*|}
  psql -h 127.0.0.1 -p 5439 -U box -d postgres -qc "DROP DATABASE IF EXISTS $db WITH (FORCE)" -c "CREATE DATABASE $db"
  psql -h 127.0.0.1 -p 5439 -U box -d "$db" -q -v ON_ERROR_STOP=1 -f "postgres/$f" >/dev/null
done
PGHOST=127.0.0.1 PGPORT=5439 PGUSER=box python3 seed/seed_all.py postgres | tail -2
