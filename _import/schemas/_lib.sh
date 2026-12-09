#!/usr/bin/env bash
# =====================================================================
# _lib.sh - shared configuration + helpers for the schema harness.
# Sourced by run_all.sh and connect.sh.  Single place to change config.
# =====================================================================

SCHEMA_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_DIR="$(cd "$SCHEMA_DIR/.." && pwd)"
MANIFEST_FILE="$SCHEMA_DIR/manifest.tsv"
LOG_DIR="$SCHEMA_DIR/logs"

# Shared password for every schema owner.
SCHEMA_PWD="${SCHEMA_PWD:?set SCHEMA_PWD in the environment (see .env.example)}"

# Pull a value from the repo .env file (first match wins).
get_env() {
  grep -E "^$1=" "$REPO_DIR/.env" 2>/dev/null | head -1 | cut -d= -f2-
}

# Resolve connection settings (env wins, then .env, then defaults).
SQLCL_BIN="${SQLCL_BIN_OVERRIDE:-$HOME/sqlcl/sqlcl/bin/sql}"
[ -x "$SQLCL_BIN" ] || SQLCL_BIN="$(command -v sql || true)"
TNS_ADMIN="${TNS_ADMIN:-$(get_env ORACLE_WALLET_PATH)}"
DB_DSN="${DB_DSN:-$(get_env DB_DSN)}"
ADMIN_USER="${ADMIN_USER:-$(get_env DB_USER)}"
ADMIN_PWD="${ADMIN_PWD:-$(get_env DB_PASSWORD)}"
export TNS_ADMIN

# Emit manifest rows as "tier<TAB>id<TAB>file<TAB>owner<TAB>expected",
# skipping comments and blank lines.
manifest_rows() {
  grep -vE '^\s*(#|$)' "$MANIFEST_FILE"
}

# Look up a manifest row by short id (t1a) or owner (SALES_ORDER),
# case-insensitive.  Prints the matching row, or nothing if not found.
manifest_lookup() {
  local key
  key="$(echo "$1" | tr '[:lower:]' '[:upper:]')"
  manifest_rows | awk -F'\t' -v k="$key" '
    toupper($2)==k || toupper($4)==k { print; exit }'
}

# Connection string for a given owner ("ADMIN" uses the admin password).
conn_string() {
  local owner="$1"
  if [ "$(echo "$owner" | tr '[:lower:]' '[:upper:]')" = "$(echo "$ADMIN_USER" | tr '[:lower:]' '[:upper:]')" ]; then
    echo "$ADMIN_USER/$ADMIN_PWD@$DB_DSN"
  else
    echo "$owner/$SCHEMA_PWD@$DB_DSN"
  fi
}

# ---- MySQL settings -------------------------------------------------
# Default mode runs MySQL in a Docker container so no local client/server
# install is required.  Override with MYSQL_MODE=local to use a native
# `mysql` client + server.
MYSQL_MODE="${MYSQL_MODE:-docker}"
MYSQL_CONTAINER="${MYSQL_CONTAINER:-mysql-bench}"
MYSQL_IMAGE="${MYSQL_IMAGE:-mysql:8.4}"
MYSQL_ROOT_PWD="${MYSQL_ROOT_PWD:-$(get_env MYSQL_ROOT_PWD)}"
: "${MYSQL_ROOT_PWD:?set MYSQL_ROOT_PWD in the environment (see .env.example)}"
MYSQL_HOST="${MYSQL_HOST:-127.0.0.1}"
MYSQL_PORT="${MYSQL_PORT:-3306}"
MYSQL_BIN="${MYSQL_BIN:-$(command -v mysql || echo mysql)}"

# Owner (Oracle schema) -> MySQL database name.
db_name() { echo "$1" | tr '[:upper:]' '[:lower:]'; }

# Pipe SQL from stdin into MySQL.  Optional arg: default database.
myq() {
  local db="${1:-}"
  if [ "$MYSQL_MODE" = "docker" ]; then
    docker exec -i -e MYSQL_PWD="$MYSQL_ROOT_PWD" "$MYSQL_CONTAINER" \
      mysql -uroot --default-character-set=utf8mb4 ${db:+"$db"}
  else
    MYSQL_PWD="$MYSQL_ROOT_PWD" "$MYSQL_BIN" \
      -h"$MYSQL_HOST" -P"$MYSQL_PORT" -uroot --default-character-set=utf8mb4 ${db:+"$db"}
  fi
}

# ---- PostgreSQL settings --------------------------------------------
# Default mode runs Postgres in a Docker container.  Override with
# PG_MODE=local to use a native `psql` client + server.
PG_MODE="${PG_MODE:-docker}"
PG_CONTAINER="${PG_CONTAINER:-pg-bench}"
PG_IMAGE="${PG_IMAGE:-postgres:16}"
PG_PWD="${PG_PWD:-$(get_env PG_PWD)}"
: "${PG_PWD:?set PG_PWD in the environment (see .env.example)}"
PG_HOST="${PG_HOST:-127.0.0.1}"
PG_PORT="${PG_PORT:-5432}"
PG_USER="${PG_USER:-postgres}"
PG_BIN="${PG_BIN:-$(command -v psql || echo psql)}"

# Pipe SQL from stdin into Postgres.
#   pgq [db] [extra psql args...]   (db defaults to 'postgres')
pgq() {
  local db="${1:-postgres}"; [ $# -gt 0 ] && shift
  if [ "$PG_MODE" = "docker" ]; then
    docker exec -i -e PGPASSWORD="$PG_PWD" "$PG_CONTAINER" \
      psql -v ON_ERROR_STOP=1 -X -q -U "$PG_USER" -d "$db" "$@"
  else
    PGPASSWORD="$PG_PWD" "$PG_BIN" -v ON_ERROR_STOP=1 -X -q \
      -h "$PG_HOST" -p "$PG_PORT" -U "$PG_USER" -d "$db" "$@"
  fi
}

# ---- SQL Server settings --------------------------------------------
# On Apple Silicon, Microsoft's mssql/server:2022 image fails under
# Rosetta/amd64 emulation ("rosetta error: unable to mmap ELF").  We
# therefore default to Azure SQL Edge, Microsoft's arm64-native SQL
# engine (same T-SQL).  Override MSSQL_IMAGE/MSSQL_PLATFORM to use the
# full SQL Server image on an amd64 host.
MSSQL_CONTAINER="${MSSQL_CONTAINER:-mssql-bench}"
MSSQL_IMAGE="${MSSQL_IMAGE:-mcr.microsoft.com/azure-sql-edge:latest}"
MSSQL_PLATFORM="${MSSQL_PLATFORM:-}"   # e.g. linux/amd64 for mssql/server
MSSQL_SA_PWD="${MSSQL_SA_PWD:-$(get_env MSSQL_SA_PWD)}"
: "${MSSQL_SA_PWD:?set MSSQL_SA_PWD in the environment (see .env.example)}"
MSSQL_HOST="${MSSQL_HOST:-127.0.0.1}"
MSSQL_PORT="${MSSQL_PORT:-1433}"
# Path to sqlcmd inside the container (used only if no local sqlcmd exists).
MSSQL_SQLCMD="${MSSQL_SQLCMD:-/opt/mssql-tools18/bin/sqlcmd}"

# Detect the actual sqlcmd path inside the running container (docker fallback).
mssql_resolve_sqlcmd() {
  local p
  p=$(docker exec "$MSSQL_CONTAINER" sh -lc \
      'ls /opt/mssql-tools18/bin/sqlcmd /opt/mssql-tools/bin/sqlcmd 2>/dev/null | head -1' \
      2>/dev/null | tr -d '\r')
  [ -n "$p" ] && MSSQL_SQLCMD="$p"
}

# Pipe SQL from stdin (or pass extra sqlcmd args) into SQL Server.
#   msq [db] [extra sqlcmd args...]   (db defaults to 'master')
# Prefers a local `sqlcmd` over TCP (works with Azure SQL Edge, which
# does not bundle the tools); falls back to sqlcmd inside the container.
# -C trusts the self-signed TLS cert; -b returns an error code on failure.
msq() {
  local db="${1:-master}"; [ $# -gt 0 ] && shift
  if [ "${MSSQL_CLIENT:-auto}" != "docker" ] && command -v sqlcmd >/dev/null 2>&1; then
    sqlcmd -S "$MSSQL_HOST,$MSSQL_PORT" -U sa -P "$MSSQL_SA_PWD" -C -b -d "$db" "$@"
  else
    docker exec -i "$MSSQL_CONTAINER" "$MSSQL_SQLCMD" \
      -S localhost -U sa -P "$MSSQL_SA_PWD" -C -b -d "$db" "$@"
  fi
}

# Colours / status helpers.
c_green=$'\033[32m'; c_red=$'\033[31m'; c_yellow=$'\033[33m'; c_reset=$'\033[0m'
ok()   { echo "${c_green}[ OK ]${c_reset} $*"; }
fail() { echo "${c_red}[FAIL]${c_reset} $*"; }
info() { echo "${c_yellow}[ .. ]${c_reset} $*"; }
