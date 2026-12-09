#!/usr/bin/env bash
# =====================================================================
# run_all_mysql.sh - Build the six benchmark schemas on MySQL in tier
# order.  MySQL "schemas" are databases: each domain gets its own
# database (sales_order, university, asset_mgmt, ...).
#
# Same manifest.tsv and tier-first / stop-on-Tier-1-failure logic as the
# Oracle runner (run_all.sh).  DDL is read from schemas/mysql/.
#
# By default MySQL runs in a Docker container (MYSQL_MODE=docker) so no
# local install is needed; set MYSQL_MODE=local to use a native client.
#
# Usage:
#   ./run_all_mysql.sh              # (re)create all six databases + load
#   ./run_all_mysql.sh --tier 1     # only Tier 1
#   ./run_all_mysql.sh --dry-run    # print plan only
#   ./run_all_mysql.sh --up         # also start the Docker MySQL container
# =====================================================================
set -uo pipefail
source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/_lib.sh"
MYSQL_DIR="$SCHEMA_DIR/mysql"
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
echo " Six-Schema build harness (MySQL)"
echo " mode  : $MYSQL_MODE   container: $MYSQL_CONTAINER ($MYSQL_IMAGE)"
echo " ddl   : $MYSQL_DIR"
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

# ---- optionally start a Docker MySQL --------------------------------
if [ "$DO_UP" = 1 ] && [ "$MYSQL_MODE" = "docker" ]; then
  if ! docker info >/dev/null 2>&1; then
    fail "Docker daemon not running. Start Docker Desktop and retry."; exit 1
  fi
  if docker ps -a --format '{{.Names}}' | grep -qx "$MYSQL_CONTAINER"; then
    info "Container $MYSQL_CONTAINER already exists; (re)starting it."
    docker start "$MYSQL_CONTAINER" >/dev/null
  else
    info "Launching $MYSQL_IMAGE as $MYSQL_CONTAINER ..."
    docker run -d --name "$MYSQL_CONTAINER" \
      -e MYSQL_ROOT_PASSWORD="$MYSQL_ROOT_PWD" \
      -p "${MYSQL_PORT}:3306" "$MYSQL_IMAGE" >/dev/null
  fi
fi

# ---- preflight connectivity check (wait for server to be ready) -----
info "Waiting for MySQL to accept connections ..."
ready=0
for i in $(seq 1 60); do
  if echo "SELECT 1;" | myq >/dev/null 2>&1; then ready=1; break; fi
  sleep 2
done
if [ "$ready" != 1 ]; then
  fail "Cannot connect to MySQL ($MYSQL_MODE)."
  echo "  If using docker, run with --up first, or check 'docker logs $MYSQL_CONTAINER'."
  exit 1
fi
ver=$(echo "SELECT VERSION();" | myq 2>/dev/null | tail -1)
ok "Connected to MySQL $ver"

# ---- load each schema in tier order ---------------------------------
overall_rc=0
while IFS=$'\t' read -r tier id f owner exp; do
  [ "$ONLY_TIER" != 0 ] && [ "$tier" != "$ONLY_TIER" ] && continue

  db="$(db_name "$owner")"
  log="$LOG_DIR/mysql_${f%.sql}.log"
  info "Tier $tier  loading $f into db '$db' (expect $exp tables) ..."

  # (re)create the database
  printf 'DROP DATABASE IF EXISTS `%s`; CREATE DATABASE `%s`;\n' "$db" "$db" \
    | myq > "$log" 2>&1
  if [ "${PIPESTATUS[1]:-1}" != 0 ]; then
    fail "Could not (re)create database $db"; tail -n 10 "$log" | sed 's/^/      /'
    [ "$tier" = 1 ] && exit 1; overall_rc=1; continue
  fi

  # load DDL
  myq "$db" < "$MYSQL_DIR/$f" >> "$log" 2>&1
  rc=$?
  if [ "$rc" != 0 ]; then
    fail "$f failed (rc=$rc). Tail of log:"; tail -n 15 "$log" | sed 's/^/      /'
    if [ "$tier" = 1 ]; then
      fail "Tier 1 failure - aborting before larger schemas."; exit 1
    fi
    overall_rc=1; continue
  fi

  # validate table count
  actual=$(printf "SELECT COUNT(*) FROM information_schema.tables WHERE table_schema='%s';\n" "$db" \
    | myq 2>/dev/null | tail -1 | tr -d '[:space:]')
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
  ok "All requested MySQL databases built and validated."
else
  fail "One or more Tier 2/3 databases had issues - review logs in $LOG_DIR."
fi
exit $overall_rc
