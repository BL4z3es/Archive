#!/usr/bin/env bash
#
# One-time, as root, on the server: native PostgreSQL for Archive. No containers.
#
#   sudo deploy/postgres-setup.sh            set up (idempotent: re-run any time)
#   sudo deploy/postgres-setup.sh --print    show what it would use, change nothing
#
# It creates two clusters of their own, so Archive can never disturb another
# application's database on this machine (Nebula's lives in the main cluster):
#
#   cluster     port   reachable from                    auth                  holds
#   archive     5433   unix socket only (no TCP)         peer: OS user archive real memory
#   archivedev  5434   127.0.0.1, ::1, tailnet           password archive_dev  fictional test data only
#
# The production cluster has no TCP listener and no password: the archive
# service connects over the socket as the OS user `archive`, so there is no
# credential that could leak. The dev cluster's password is deliberately not
# a secret: it is what workers (claude-tasks sessions on loopback) and the
# laptop (over Tailscale) use for tests, and it must only ever hold fictional
# data (RULES R18).
#
# vector is not a trusted extension, so vector, pg_trgm and pgcrypto are
# installed into template1 of each cluster: every tenant database Archive
# creates inherits them without superuser rights.
#
# Settings, from the environment:
#   PG_MAJOR      the newest installed major, else 16
#   PROD_PORT     5433
#   DEV_PORT      5434
#   DEV_TAILNET   true: dev cluster also listens on this machine's Tailscale IPv4
#   SERVICE_USER  archive (the OS user and the production role)

set -euo pipefail

PROD_PORT="${PROD_PORT:-5433}"
DEV_PORT="${DEV_PORT:-5434}"
DEV_TAILNET="${DEV_TAILNET:-true}"
SERVICE_USER="${SERVICE_USER:-archive}"
DEV_ROLE=archive_dev
DEV_PASSWORD=archive_dev
PROD_CLUSTER=archive
DEV_CLUSTER=archivedev

log()  { printf '\033[1m==>\033[0m %s\n' "$*"; }
warn() { printf '\033[33mwarning:\033[0m %s\n' "$*" >&2; }
die()  { printf '\033[31merror:\033[0m %s\n' "$*" >&2; exit 1; }

detect_major() {
    if [[ -n "${PG_MAJOR:-}" ]]; then echo "$PG_MAJOR"; return; fi
    local newest
    newest="$(ls /usr/lib/postgresql 2>/dev/null | grep -E '^[0-9]+$' | sort -n | tail -1 || true)"
    echo "${newest:-16}"
}
PG_MAJOR="$(detect_major)"

tailnet_ip() {
    [[ "$DEV_TAILNET" == true ]] || return 0
    command -v tailscale >/dev/null 2>&1 || return 0
    tailscale ip -4 2>/dev/null | head -1 || true
}
TS_IP="$(tailnet_ip)"

if [[ "${1:-}" == "--print" ]]; then
    printf 'PG_MAJOR=%s PROD_PORT=%s DEV_PORT=%s SERVICE_USER=%s DEV_TAILNET_IP=%s\n' \
        "$PG_MAJOR" "$PROD_PORT" "$DEV_PORT" "$SERVICE_USER" "${TS_IP:-none}"
    exit 0
fi

[[ $EUID -eq 0 ]] || die "Run this with sudo."
command -v apt-get >/dev/null || die "This script supports Debian/Ubuntu (apt, pg_createcluster) only."

# ------------------------------------------------------------- memory ----
avail_mb="$(awk '/MemAvailable/ {print int($2/1024)}' /proc/meminfo)"
log "Available memory: ${avail_mb} MB"
(( avail_mb >= 1024 )) || warn "Under 1 GB available. Two small clusters plus Archive's embedding model may not fit next to what already runs here."

# ----------------------------------------------------------- packages ----
pkgs=()
dpkg -s "postgresql-$PG_MAJOR" >/dev/null 2>&1 || pkgs+=("postgresql-$PG_MAJOR")
dpkg -s "postgresql-$PG_MAJOR-pgvector" >/dev/null 2>&1 || pkgs+=("postgresql-$PG_MAJOR-pgvector")
if (( ${#pkgs[@]} )); then
    log "Installing ${pkgs[*]}"
    apt-get update -qq
    # Installing a server package can create a 'main' cluster if none exists.
    # It never touches clusters that already exist.
    DEBIAN_FRONTEND=noninteractive apt-get install -y -qq "${pkgs[@]}"
else
    log "postgresql-$PG_MAJOR and its pgvector are installed"
fi
command -v pg_createcluster >/dev/null || die "pg_createcluster not found (postgresql-common)."

# --------------------------------------------------------- OS account ----
if ! id "$SERVICE_USER" >/dev/null 2>&1; then
    log "Creating OS user $SERVICE_USER"
    # A real shell: easy-deploy's CI key runs deploy.sh as this user over SSH.
    useradd --create-home --shell /bin/bash "$SERVICE_USER"
else
    log "OS user $SERVICE_USER exists"
fi

# ----------------------------------------------------------- helpers ----
have_cluster() { pg_lsclusters -h 2>/dev/null | awk -v v="$PG_MAJOR" -v c="$1" '$1==v && $2==c {f=1} END {exit !f}'; }
conf_dir()     { echo "/etc/postgresql/$PG_MAJOR/$1"; }

start_cluster() {
    if [[ -d /run/systemd/system ]]; then
        systemctl enable --now "postgresql@$PG_MAJOR-$1" >/dev/null
        systemctl restart "postgresql@$PG_MAJOR-$1"
    else
        pg_ctlcluster "$PG_MAJOR" "$1" restart 2>/dev/null || pg_ctlcluster "$PG_MAJOR" "$1" start
    fi
}

psql_c() { # cluster port sql...
    local port="$1"; shift
    PGOPTIONS="-c client_min_messages=warning" runuser -u postgres -- psql -X -q -v ON_ERROR_STOP=1 -p "$port" -h /var/run/postgresql "$@"
}

ensure_cluster() { # name port
    if have_cluster "$1"; then
        log "Cluster $PG_MAJOR/$1 exists"
    else
        log "Creating cluster $PG_MAJOR/$1 on port $2"
        # UTF8 + C.UTF-8 explicitly: a cluster inheriting a C/POSIX locale is SQL_ASCII,
        # and its text search splits Turkish words apart (RULES R15).
        pg_createcluster "$PG_MAJOR" "$1" --port "$2" --start-conf auto \
            --encoding UTF8 --locale C.UTF-8 >/dev/null
    fi
}

write_conf() { # name listen shared_buffers
    local d; d="$(conf_dir "$1")"
    install -d -o postgres -g postgres "$d/conf.d"
    cat > "$d/conf.d/archive.conf" <<CONF
# Written by Archive's deploy/postgres-setup.sh. Re-running it rewrites this file.
listen_addresses = '$2'
shared_buffers = $3
max_connections = 100
password_encryption = scram-sha-256
CONF
    chown postgres:postgres "$d/conf.d/archive.conf"
    grep -qE "^include_dir *= *'conf.d'" "$d/postgresql.conf" \
        || echo "include_dir = 'conf.d'" >> "$d/postgresql.conf"
}

check_encoding() { # name port
    local enc
    enc="$(psql_c "$2" -d template1 -tAc "SHOW server_encoding")"
    [[ "$enc" == UTF8 ]] || die "Cluster $PG_MAJOR/$1 is $enc, not UTF8. Archive needs UTF8 (RULES R15). If it holds nothing yet: sudo pg_dropcluster --stop $PG_MAJOR $1, then re-run this script."
}

template_extensions() { # port
    psql_c "$1" -d template1 -c "CREATE EXTENSION IF NOT EXISTS vector; CREATE EXTENSION IF NOT EXISTS pg_trgm; CREATE EXTENSION IF NOT EXISTS pgcrypto;"
}

# ------------------------------------------------- production cluster ----
ensure_cluster "$PROD_CLUSTER" "$PROD_PORT"
write_conf "$PROD_CLUSTER" "" "128MB"
cat > "$(conf_dir "$PROD_CLUSTER")/pg_hba.conf" <<HBA
# Written by Archive's deploy/postgres-setup.sh. Socket only; peer auth only.
local   all   postgres        peer
local   all   $SERVICE_USER   peer
HBA
chown postgres:postgres "$(conf_dir "$PROD_CLUSTER")/pg_hba.conf"
start_cluster "$PROD_CLUSTER"
check_encoding "$PROD_CLUSTER" "$PROD_PORT"
psql_c "$PROD_PORT" -d postgres <<SQL
SELECT 'CREATE ROLE $SERVICE_USER LOGIN CREATEDB' WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = '$SERVICE_USER')\gexec
SELECT 'CREATE DATABASE archive_control OWNER $SERVICE_USER' WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'archive_control')\gexec
SQL
template_extensions "$PROD_PORT"
psql_c "$PROD_PORT" -d archive_control -c "CREATE EXTENSION IF NOT EXISTS vector; CREATE EXTENSION IF NOT EXISTS pg_trgm; CREATE EXTENSION IF NOT EXISTS pgcrypto;"

# -------------------------------------------------------- dev cluster ----
listen="localhost"
[[ -n "$TS_IP" ]] && listen="localhost,$TS_IP"
ensure_cluster "$DEV_CLUSTER" "$DEV_PORT"
write_conf "$DEV_CLUSTER" "$listen" "64MB"
cat > "$(conf_dir "$DEV_CLUSTER")/pg_hba.conf" <<HBA
# Written by Archive's deploy/postgres-setup.sh. Fictional test data only.
local   all   postgres                    peer
host    all   $DEV_ROLE   127.0.0.1/32    scram-sha-256
host    all   $DEV_ROLE   ::1/128         scram-sha-256
host    all   $DEV_ROLE   100.64.0.0/10   scram-sha-256
HBA
chown postgres:postgres "$(conf_dir "$DEV_CLUSTER")/pg_hba.conf"
start_cluster "$DEV_CLUSTER"
check_encoding "$DEV_CLUSTER" "$DEV_PORT"
psql_c "$DEV_PORT" -d postgres <<SQL
SELECT 'CREATE ROLE $DEV_ROLE LOGIN CREATEDB' WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = '$DEV_ROLE')\gexec
ALTER ROLE $DEV_ROLE PASSWORD '$DEV_PASSWORD';
SQL
template_extensions "$DEV_PORT"

# ------------------------------------------------------------- report ----
log "Done."
pg_lsclusters
cat <<REPORT

Production (on this machine, as $SERVICE_USER):
  sudo -u $SERVICE_USER psql -h /var/run/postgresql -p $PROD_PORT -d archive_control -c "SELECT extversion FROM pg_extension WHERE extname = 'vector'"
  expected: 0.6.0 (or newer)
Dev / tests (workers on loopback; laptop over Tailscale${TS_IP:+ at $TS_IP}):
  PGPASSWORD=$DEV_PASSWORD psql -h 127.0.0.1 -p $DEV_PORT -U $DEV_ROLE -d postgres -c 'SELECT 1'
  expected: one row, 1

Nothing to hide from claude-tasks sessions: production has no password and
accepts only the OS user $SERVICE_USER.
REPORT
