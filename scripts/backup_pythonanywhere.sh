#!/usr/bin/env bash
set -euo pipefail

: "${BACKUP_ROOT:?Set BACKUP_ROOT}"
: "${BACKUP_MYSQL_CNF:?Set BACKUP_MYSQL_CNF to a mode-600 MySQL client file}"
: "${BACKUP_DATABASE:?Set BACKUP_DATABASE}"
: "${BACKUP_MEDIA_ROOT:?Set BACKUP_MEDIA_ROOT}"
: "${RCLONE_DEST:?Set RCLONE_DEST to the configured B2/S3 rclone destination}"

backup_date="$(date -u +%F)"
backup_dir="${BACKUP_ROOT}/${backup_date}"
mkdir -p "$backup_dir/db" "$backup_dir/media"

mysqldump --defaults-extra-file="$BACKUP_MYSQL_CNF" --single-transaction --routines --triggers "$BACKUP_DATABASE" \
  | gzip -9 > "${backup_dir}/db/shivaniarts_${backup_date}.sql.gz"
gzip -t "${backup_dir}/db/shivaniarts_${backup_date}.sql.gz"
tar -czf "${backup_dir}/media/media_${backup_date}.tar.gz" -C "$BACKUP_MEDIA_ROOT" .
tar -tzf "${backup_dir}/media/media_${backup_date}.tar.gz" >/dev/null

rclone copy "$backup_dir" "${RCLONE_DEST}/${backup_date}" --checksum
rclone check "$backup_dir" "${RCLONE_DEST}/${backup_date}" --one-way
find "$BACKUP_ROOT" -mindepth 1 -maxdepth 1 -type d -mtime +30 -exec rm -rf -- {} +
rclone delete "$RCLONE_DEST" --min-age 30d
