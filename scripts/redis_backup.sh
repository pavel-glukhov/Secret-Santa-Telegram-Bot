#!/bin/bash
# Redis snapshot (draw jobs, FSM states, languages): $BACKUP_ROOT/redis/redis_<time>.rdb.gz
source "$(dirname -- "${BASH_SOURCE[0]}")/backup_common.sh"

DIR="$BACKUP_ROOT/redis"
mkdir -p "$DIR" || fail "cannot create $DIR"
FILE="$DIR/redis_$(date +%Y%m%d_%H%M%S).rdb"

redis() {
    compose exec -T redis redis-cli -a "$REDIS_PASSWORD" --no-auth-warning "$@" | tr -d '\r'
}

# BGSAVE does not block the bot like SAVE does; wait until the snapshot is newer
BEFORE=$(redis LASTSAVE) || fail "Redis is not reachable"
redis BGSAVE > /dev/null || fail "Redis BGSAVE failed"
for _ in $(seq 1 60); do
    sleep 1
    [ "$(redis LASTSAVE)" != "$BEFORE" ] && break
done
[ "$(redis LASTSAVE)" != "$BEFORE" ] || fail "Redis snapshot did not finish in 60 seconds"

compose cp redis:/data/dump.rdb "$FILE" || fail "Redis snapshot copy failed"
gzip "$FILE" || fail "Redis backup compression failed"

remove_old "$DIR" "*.rdb.gz"
echo "✅ Redis backup saved to $FILE.gz"
