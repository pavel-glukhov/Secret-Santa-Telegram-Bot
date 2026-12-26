# Бэкапы

Контейнер `backup` запускается вместе с ботом и каждый день в 03:00 копирует PostgreSQL и Redis в папку `backups`. Копии
хранятся 7 дней. Неудавшийся бэкап повторяется каждый час, а в `TELEGRAM_CHAT_ID` приходит сообщение.

> **Храните `ENCRYPT_SECRET_KEY` отдельно от бэкапов**: без него адреса и телефоны не расшифровать. Сами файлы не
> зашифрованы: имена и пожелания прочтёт любой, у кого они есть.

```bash
docker compose exec backup backup run       # сделать бэкап сейчас
docker compose exec backup backup check     # проверить настройки и все места хранения
docker compose exec backup backup list      # показать бэкапы
```

## Настройки

В `.env`; после изменения выполните `docker compose up -d backup`:

| Переменная | Описание |
|--|--|
| `BACKUP_ROOT` | Папка для бэкапов. На Windows указывайте путь Windows: `D:/backups/santa` |
| `BACKUP_EXTRA_ROOT` | Вторая папка, например на другом диске |
| `BACKUP_KEEP_DAYS` | Сколько дней хранить копии, `0` — всегда |

Время и облачные хранилища задаются в `config/backup/backup.json`. Этот файл соберёт
[мастер запуска](https://pavel-glukhov.github.io/Secret-Santa-Telegram-Bot/setup/), все параметры есть в
[backup.example.json](../config/backup/backup.example.json). Перезапуск не нужен.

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

- `/backups_extra` — папка из `BACKUP_EXTRA_ROOT`.
- Двум местам одного типа нужно имя `name`. `"enabled": false` выключает место хранения.
- Файлы с ключами кладите тоже в `config/backup`, git их не видит.

### Google Диск, личный аккаунт

Установите [rclone](https://rclone.org/downloads/) на компьютер с браузером, создайте
[свой client ID](https://rclone.org/drive/#making-your-own-client-id) и выполните:

```bash
rclone authorize "drive" "<client_id>" "<client_secret>"
```

Напечатанный JSON сохраните как `config/backup/google_token.json`:

```json
{"type": "google", "client_id": "...", "client_secret": "...", "token_file": "google_token.json"}
```

### Google Workspace

Создайте сервисный аккаунт с включённым Drive API и добавьте его email на общий диск с ролью контент-менеджера:

```json
{"type": "google", "shared_drive": "<ID общего диска>", "service_account_file": "gdrive_key.json"}
```

### Другое хранилище

S3, SFTP, WebDAV, Яндекс Диск и [всё, что поддерживает rclone](https://rclone.org/overview/). Скопируйте свой
`rclone.conf` в `config/backup`:

```json
{"type": "rclone", "config_file": "rclone.conf", "remote": "nas:backups/santa"}
```

Чтобы шифровать копии, используйте хранилище типа [crypt](https://rclone.org/crypt/).

## Восстановление

**Текущие данные заменяются.** Повреждённый бэкап не загрузится, текущие данные тогда останутся.

```bash
docker compose stop backend
docker compose exec backup backup list
docker compose exec backup backup restore 20261226_030000
docker compose up -d
```

`--from google` берёт бэкап из другого места, `--only postgres` или `--only redis` восстанавливает одну базу.

**На новом сервере** положите на место `.env` с тем же `ENCRYPT_SECRET_KEY` и папку `config/backup`, выполните
`docker compose up -d db redis backup`, затем восстанавливайте как выше.

## Переход PostgreSQL на новую мажорную версию

Новая версия начинает с пустой базы, старые данные остаются в своём томе:

```bash
docker compose exec backup backup run       # ещё на старой версии, запомните время
git pull
docker compose stop backend
docker compose up -d --build db redis backup
docker compose exec backup backup restore <время> --only postgres
docker compose up -d
```
