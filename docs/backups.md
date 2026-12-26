# Backups

The `backup` container starts together with the bot and copies PostgreSQL and Redis every day at 03:00 into the folder
`backups`. The copies are kept for 7 days. A backup that failed is tried again every hour, and `TELEGRAM_CHAT_ID` gets a
message.

> **Keep `ENCRYPT_SECRET_KEY` apart from the backups**: without it the addresses and phone numbers cannot be decrypted.
> The files themselves are not encrypted, names and wishes can be read by anyone who has them.

```bash
docker compose exec backup backup run       # make a backup now
docker compose exec backup backup check     # check the settings and every destination
docker compose exec backup backup list      # show the backups
```

## Settings

In `.env`; after a change run `docker compose up -d backup`:

| Variable | Description |
|--|--|
| `BACKUP_ROOT` | The folder for the backups. On Windows give a Windows path: `D:/backups/santa` |
| `BACKUP_EXTRA_ROOT` | A second folder, e.g. on another disk |
| `BACKUP_KEEP_DAYS` | Days the copies are kept, `0`: forever |

The time and the cloud storages are in `config/backup/backup.json`. The
[setup page](https://pavel-glukhov.github.io/Secret-Santa-Telegram-Bot/setup/) makes this file, all its options are in
[backup.example.json](../config/backup/backup.example.json). No restart is needed.

```json
{
  "times": ["03:00", "15:00"],
  "destinations": [
    {"type": "local"},
    {"type": "local", "name": "disk2", "path": "/backups_extra"},
    {"type": "google", "folder": "db_backup", "keep_days": 30, "token_file": "google_token.json"}
  ]
}
```

- `/backups_extra` is the folder from `BACKUP_EXTRA_ROOT`.
- Two destinations of one type need a `name`. `"enabled": false` turns a destination off.
- Put the files with keys into `config/backup` too, git does not see them.

### Google Drive, a personal account

Install [rclone](https://rclone.org/downloads/) on a computer with a browser, create
[your own client ID](https://rclone.org/drive/#making-your-own-client-id) and run:

```bash
rclone authorize "drive" "<client_id>" "<client_secret>"
```

Save the JSON it prints as `config/backup/google_token.json`:

```json
{"type": "google", "client_id": "...", "client_secret": "...", "token_file": "google_token.json"}
```

### Google Workspace

Create a service account with the Drive API enabled and add its email to a shared drive as a content manager:

```json
{"type": "google", "shared_drive": "<ID of the shared drive>", "service_account_file": "gdrive_key.json"}
```

### Another storage

S3, SFTP, WebDAV and [everything else rclone supports](https://rclone.org/overview/). Copy your `rclone.conf` to
`config/backup`:

```json
{"type": "rclone", "config_file": "rclone.conf", "remote": "nas:backups/santa"}
```

To encrypt the copies, use a [crypt](https://rclone.org/crypt/) remote.

## Restoring

**The current data are replaced.** A damaged backup is refused, the current data then stay.

```bash
docker compose stop backend
docker compose exec backup backup list
docker compose exec backup backup restore 20261226_030000
docker compose up -d
```

`--from google` takes the backup from another destination, `--only postgres` or `--only redis` restores one database.

**On a new server** put `.env` with the same `ENCRYPT_SECRET_KEY` and the folder `config/backup` in place, run
`docker compose up -d db redis backup`, then restore as above.

## Upgrading PostgreSQL to a new major version

The new version starts with an empty database, the old data stay in their own volume:

```bash
docker compose exec backup backup run       # still on the old version, note the time
git pull
docker compose stop backend
docker compose up -d --build db redis backup
docker compose exec backup backup restore <time> --only postgres
docker compose up -d
```
