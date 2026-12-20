#!/bin/bash
# PostgreSQL dump: $BACKUP_ROOT/postgres/db_backup_<time>.sql.gz
source "$(dirname -- "${BASH_SOURCE[0]}")/backup_common.sh"

DIR="$BACKUP_ROOT/postgres"
mkdir -p "$DIR" || fail "cannot create $DIR"
FILE="$DIR/db_backup_$(date +%Y%m%d_%H%M%S).sql.gz"
PARTIAL="$FILE.partial"

# a failed dump must not look like a backup: write to .partial, check, rename
if ! compose exec -T db pg_dump --clean --if-exists -U "$DATABASE_USER" -d "$DATABASE_NAME" | gzip > "$PARTIAL"; then
    rm -f "$PARTIAL"
    fail "PostgreSQL dump failed"
fi
gzip -t "$PARTIAL" || { rm -f "$PARTIAL"; fail "PostgreSQL dump is corrupted"; }
mv "$PARTIAL" "$FILE"

remove_old "$DIR" "*.sql.gz"
echo "✅ PostgreSQL backup saved to $FILE"
