# Backups of PostgreSQL and Redis. The clients must not be older than the servers in docker-compose.base.yaml:
# change the versions together (redis-server is needed to restore a snapshot).
FROM rclone/rclone:1.76.1 AS rclone

FROM redis:8.12.2-alpine
RUN apk add --no-cache postgresql18-client python3 tzdata
COPY --from=rclone /usr/local/bin/rclone /usr/local/bin/rclone
COPY santa_backup /opt/santa_backup
RUN printf '#!/bin/sh\nexec python3 -m santa_backup "$@"\n' > /usr/local/bin/backup && chmod +x /usr/local/bin/backup

ENV PYTHONPATH=/opt PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /tmp
ENTRYPOINT []
CMD ["backup", "schedule"]
