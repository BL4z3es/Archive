#!/usr/bin/env bash
#
# Create /etc/archive/archive.env for production, once (root). Idempotent:
# an existing file is never touched. Run it BEFORE the first
# `sudo deploy/install.sh --ci-key`: install.sh reads ENV_FILE before its
# on_install hook runs (on_install calls this script again as a fallback).
#
#   sudo deploy/make-env.sh
#
# The values come from the production block (#PROD lines) of .env.example,
# with a fresh random service token. Nothing secret is printed.

set -euo pipefail
SERVICE_USER="${SERVICE_USER:-archive}"
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"
ENV_FILE=/etc/archive/archive.env

[[ $EUID -eq 0 ]] || { echo "Run this with sudo." >&2; exit 1; }
id "$SERVICE_USER" >/dev/null 2>&1 || { echo "No OS user $SERVICE_USER: run deploy/postgres-setup.sh first." >&2; exit 1; }

install -d -o root -g "$SERVICE_USER" -m 0750 /etc/archive
if [[ -f "$ENV_FILE" ]]; then
    echo "$ENV_FILE exists; left as is"
    exit 0
fi
token="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')"
umask 027
tmp="$(mktemp /etc/archive/.archive.env.XXXXXX)"
sed -n 's/^#PROD //p' "$HERE/.env.example" \
    | sed "s|^ARCHIVE_SERVICE_TOKENS=.*|ARCHIVE_SERVICE_TOKENS=$token|" > "$tmp"
chown root:"$SERVICE_USER" "$tmp"
chmod 0640 "$tmp"
mv "$tmp" "$ENV_FILE"
echo "Wrote $ENV_FILE (service token inside; read it with sudo)"
