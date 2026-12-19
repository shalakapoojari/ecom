# Database and media backup, restore, and recovery

Use daily MySQL and media backups with a second copy outside PythonAnywhere (Backblaze B2 or S3 via `rclone`). The backup destination must be a dedicated bucket/prefix with private access and lifecycle/retention configured. Keep credentials in a mode-600 MySQL client file and the user's rclone config, never in the repository or scheduled command.

## PythonAnywhere setup

1. Install `rclone` in the account and configure a remote such as `b2:shivaniarts-backups` or `s3:shivaniarts-backups`. Keep the config outside the repo and readable only by the account owner.
2. Create `~/.my.cnf` with `[client]`, `user=...`, `password=...`, and `host=...`; run `chmod 600 ~/.my.cnf`.
3. Create a backup directory and verify the account has enough disk for at least one daily staging copy.
4. Add a daily PythonAnywhere scheduled task (replace each placeholder):

```bash
BACKUP_ROOT=/home/<username>/backups BACKUP_MYSQL_CNF=/home/<username>/.my.cnf BACKUP_DATABASE='<username>$shivaniarts' BACKUP_MEDIA_ROOT=/home/<username>/ShivaniArts/media RCLONE_DEST=b2:shivaniarts-backups/<username> /bin/bash /home/<username>/ShivaniArts/scripts/backup_pythonanywhere.sh
```

The script checks the gzip and media archive, copies both to the off-site destination, runs `rclone check`, and retains 30 days locally and remotely. Confirm your remote's lifecycle/retention policy agrees with that period.

## Restore procedure

Restore into a separate staging database and media directory first. Never restore over production until the staging restore has been verified.

```bash
rclone copy b2:shivaniarts-backups/<username>/<date> /home/<username>/restore-test/<date>
gzip -t /home/<username>/restore-test/<date>/db/shivaniarts_<date>.sql.gz
gunzip -c /home/<username>/restore-test/<date>/db/shivaniarts_<date>.sql.gz | mysql --defaults-extra-file=/home/<username>/.my.cnf <staging_database>
mkdir -p /home/<username>/restore-test/media
tar -xzf /home/<username>/restore-test/<date>/media/media_<date>.tar.gz -C /home/<username>/restore-test/media
```

Then point a staging Django instance at the restored database/media and verify login, catalog images, order history, payment status, webhook records, and dashboard access. Do a restore test quarterly and after changing backup tooling; record the date and elapsed restore time.

## Recovery checklist

- Confirm the incident and choose the last known-good backup date.
- Restore the database and media into isolated staging paths; run Django checks and the manual verification above.
- Coordinate a maintenance window, take a fresh pre-restore backup, restore to production, then run migrations and `collectstatic` if code changed.
- Verify `/healthz`, storefront catalog, order pages, dashboard, and Razorpay webhook handling. Do not replay payment webhooks until idempotency and payment statuses have been checked.
- Record the recovery point, recovery time, and any lost orders/uploads.
