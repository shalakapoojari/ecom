# Database & Media Backup and Restore Procedures

## 1. Automated MySQL Backup (PythonAnywhere Scheduled Task)
Create a daily scheduled task:
```bash
mkdir -p ~/backups/db ~/backups/media
mysqldump -h <username>.mysql.pythonanywhere-services.com -u <username> -p'<mysql-password>' --single-transaction --routines --triggers <username>\$shivaniarts | gzip > ~/backups/db/shivaniarts_$(date +\%F).sql.gz
tar -czf ~/backups/media/media_$(date +\%F).tar.gz -C ~/ShivaniArts media
find ~/backups/db -type f -mtime +30 -delete
find ~/backups/media -type f -mtime +30 -delete
```

## 2. Restoring the MySQL Database
```bash
gunzip -c ~/backups/db/shivaniarts_YYYY-MM-DD.sql.gz | mysql -h <username>.mysql.pythonanywhere-services.com -u <username> -p'<mysql-password>' <username>\$shivaniarts
```

## 3. Restoring Local Media Files
```bash
tar -xzf ~/backups/media/media_YYYY-MM-DD.tar.gz -C ~/ShivaniArts
```
