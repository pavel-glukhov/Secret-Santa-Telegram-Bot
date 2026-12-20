#!/bin/bash
# Copy the local backups to Google Drive (gdrive:db_backup).
source "$(dirname -- "${BASH_SOURCE[0]}")/backup_common.sh"

docker run --rm \
  -v "$BACKUP_ROOT:/data:ro" \
  -v "$PROJECT_DIR/config/rclone/rclone.conf:/config/rclone/rclone.conf:ro" \
  -v "$PROJECT_DIR/config/rclone/gdrive_key.json:/config/rclone/gdrive_key.json:ro" \
  -e RCLONE_CONFIG=/config/rclone/rclone.conf \
  rclone/rclone:latest copy /data gdrive:db_backup --exclude "*.partial" --verbose \
  || fail "uploading backups to Google Drive failed"

echo "✅ Backups uploaded to Google Drive successfully"
