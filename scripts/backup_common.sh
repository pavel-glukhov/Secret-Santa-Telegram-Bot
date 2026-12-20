#!/bin/bash
# Shared part of the backup scripts: settings from .env, alerts, docker compose.
set -uo pipefail

SCRIPT_DIR=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" &> /dev/null && pwd)
PROJECT_DIR=$(dirname "$SCRIPT_DIR")
ENV_FILE="$PROJECT_DIR/.env"

# values may contain spaces; CR is dropped in case .env was edited on Windows
set -a
# shellcheck disable=SC1090
source <(tr -d '\r' < "$ENV_FILE")
set +a

BACKUP_ROOT=${BACKUP_ROOT:-/var/backups/secret-santa-bot}
KEEP_DAYS=${BACKUP_KEEP_DAYS:-7}

notify() {
    echo "❌ $1" >&2
    if [ -n "${TELEGRAM_TOKEN:-}" ] && [ -n "${TELEGRAM_CHAT_ID:-}" ]; then
        curl -s -m 10 -X POST "https://api.telegram.org/bot${TELEGRAM_TOKEN}/sendMessage" \
             --data-urlencode "chat_id=${TELEGRAM_CHAT_ID}" \
             --data-urlencode "text=❌ Secret Santa backup on $(hostname): $1" > /dev/null
    fi
}

fail() {
    notify "$1"
    exit 1
}

# Services by their compose name: container names depend on the project
# name ("<project>-db-1"). The compose file is taken from COMPOSE_FILE in
# .env, docker-compose.yaml by default.
compose() {
    docker compose --project-directory "$PROJECT_DIR" "$@"
}

remove_old() {
    find "$1" -name "$2" -type f -mtime +"$KEEP_DAYS" -delete
}
