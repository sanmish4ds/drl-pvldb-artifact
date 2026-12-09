#!/usr/bin/env bash
# =====================================================================
# run_all_postgres.sh - Build the six benchmark schemas on PostgreSQL
# in tier order.  Each domain gets its own database (sales_order,
# university, asset_mgmt, ...).
#
# Same manifest.tsv and tier-first / stop-on-Tier-1-failure logic as the
# Oracle and MySQL runners.  DDL is read from schemas/postgres/.
#
# By default Postgres runs in a Docker container (PG_MODE=docker);
# set PG_MODE=local to use a native psql client.
#
# Usage:
#   ./run_all_postgres.sh            # (re)create all six databases + load
#   ./run_all_postgres.sh --tier 1   # only Tier 1
#   ./run_all_postgres.sh --dry-run  # print plan only
#   ./run_all_postgres.sh --up       # also start the Docker Postgres container
# =====================================================================
set -uo pipefail
source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/_lib.sh"
PG_DIR="$SCHEMA_DIR/postgres"
mkdir -p "$LOG_DIR"

ONLY_TIER=0
DRY_RUN=0
DO_UP=0
while [ $# -gt 0 ]; do
  case "$1" in
    --tier) ONLY_TIER="$2"; shift ;;
    --dry-run) DRY_RUN=1 ;;
    --up) DO_UP=1 ;;
    *) echo "Unknown arg: $1"; exit 2 ;;
  esac
  shift
done

echo "=========================================================="
echo " Six-Schema build harness (PostgreSQL)"
echo " mode  : $PG_MODE   container: $PG_CONTAINER ($PG_IMAGE)"
echo " ddl   : $PG_DIR"
echo " logs  : $LOG_DIR"
echo "=========================================================="

if [ "$DRY_RUN" = 1 ]; then
  while IFS=$'\t' read -r tier id f owner exp; do
    [ "$ONLY_TIER" != 0 ] && [ "$tier" != "$ONLY_TIER" ] && continue
    printf "  Tier %s  %-6s %-30s -> db %-13s (%s tables)\n" \
      "$tier" "$id" "$f" "$(db_name "$owner")" "$exp"
  done < <(manifest_rows)
  exit 0
fi

# ---- optionally start a Docker Postgres -----------------------------
if [ "$DO_UP" = 1 ] && [ "$PG_MODE" = "docker" ]; then
  if ! docker info >/dev/null 2>&1; then
    fail "Docker daemon not running. Start Docker Desktop and retry."; exit 1
  fi
  if docker ps -a --format '{{.Names}}' | grep -qx "$PG_CONTAINER"; then
    info "Container $PG_CONTAINER already exists; (re)starting it."
    docker start "$PG_CONTAINER" >/dev/null
  else
    info "Launching $PG_IMAGE as $PG_CONTAINER ..."
    docker run -d --name "$PG_CONTAINER" \
      -e POSTGRES_PASSWORD="$PG_PWD" \
      -p "${PG_PORT}:5432" "$PG_IMAGE" >/dev/null
  fi
fi

# ---- preflight connectivity check (wait for server to be ready) -----
info "Waiting for PostgreSQL to accept connections ..."
ready=0
for i in $(seq 1 60); do
  if echo "SELECT 1;" | pgq >/dev/null 2>&1; then ready=1; break; fi
  sleep 2
done
if [ "$ready" != 1 ]; then
  fail "Cannot connect to PostgreSQL ($PG_MODE)."
  echo "  If using docker, run with --up first, or check 'docker logs $PG_CONTAINER'."
  exit 1
fi
ver=$(echo "SHOW server_version;" | pgq postgres -t -A 2>/dev/null | tr -d '[:space:]')
ok "Connected to PostgreSQL $ver"

# ---- load each schema in tier order ---------------------------------
overall_rc=0
while IFS=$'\t' read -r tier id f owner exp; do
  [ "$ONLY_TIER" != 0 ] && [ "$tier" != "$ONLY_TIER" ] && continue

  db="$(db_name "$owner")"
  log="$LOG_DIR/pg_${f%.sql}.log"
  info "Tier $tier  loading $f into db '$db' (expect $exp tables) ..."

  # (re)create the database (run against the maintenance 'postgres' db)
  printf 'DROP DATABASE IF EXISTS %s WITH (FORCE); CREATE DATABASE %s;\n' "$db" "$db" \
    | pgq postgres > "$log" 2>&1
  if [ "${PIPESTATUS[1]:-1}" != 0 ]; then
    fail "Could not (re)create database $db"; tail -n 10 "$log" | sed 's/^/      /'
    [ "$tier" = 1 ] && exit 1; overall_rc=1; continue
  fi

  # load DDL
  pgq "$db" < "$PG_DIR/$f" >> "$log" 2>&1
  rc=$?
  if [ "$rc" != 0 ]; then
    fail "$f failed (rc=$rc). Tail of log:"; tail -n 15 "$log" | sed 's/^/      /'
    if [ "$tier" = 1 ]; then
      fail "Tier 1 failure - aborting before larger schemas."; exit 1
    fi
    overall_rc=1; continue
  fi

  # validate table count (public schema)
  actual=$(printf "SELECT count(*) FROM information_schema.tables WHERE table_schema='public' AND table_type='BASE TABLE';\n" \
    | pgq "$db" -t -A 2>/dev/null | tr -d '[:space:]')
  if [ "$actual" = "$exp" ]; then
    ok "$db: $actual/$exp tables created."
  else
    fail "$db: expected $exp tables but found '$actual' (see $log)"
    if [ "$tier" = 1 ]; then fail "Tier 1 validation failed - aborting."; exit 1; fi
    overall_rc=1
  fi
done < <(manifest_rows)

echo "=========================================================="
if [ "$overall_rc" = 0 ]; then
  ok "All requested PostgreSQL databases built and validated."
else
  fail "One or more Tier 2/3 databases had issues - review logs in $LOG_DIR."
fi
exit $overall_rc
