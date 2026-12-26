"""
The backup container against real PostgreSQL and Redis: backup, alerts, removal of old copies, restoring.
A compose project of its own with its own data, removed at the end; needs Docker.

    python scripts/backup_test.py
"""
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ENV = """
DATABASE_NAME=santa
DATABASE_USER=santa
DATABASE_PASSWORD='pg pa$s&(1'
REDIS_PASSWORD='redis-pa$s'
REDIS_DB=0
DATABASE_HOST=db
REDIS_HOST=redis
TELEGRAM_TOKEN=1:fake
TELEGRAM_CHAT_ID=1
TELEGRAM_API_SERVER=http://telegram:8080
SERVER_TIMEZONE=Asia/Almaty
BACKUP_ROOT={root}/local
BACKUP_KEEP_DAYS=7
METRICS_ENABLED=true
"""
# the settings of the person who runs the test (.env, config/backup) must not get in
OVERRIDE = """
services:
  db:
    env_file: !reset []
  redis:
    env_file: !reset []
  backup:
    volumes: ["{root}/config:/config:ro"]
  storage:
    image: rclone/rclone:1.76.1
    command: serve webdav /data --addr :8080 --user santa --pass storage
    volumes: ["{root}/remote:/data"]
  telegram:
    build: {repo}/deploy/backup
    init: true
    command:
      - python3
      - -c
      - |
        from http.server import BaseHTTPRequestHandler, HTTPServer
        from urllib.parse import unquote_plus
        class Telegram(BaseHTTPRequestHandler):
            def do_POST(self):
                print(unquote_plus(self.rfile.read(int(self.headers["Content-Length"])).decode()), flush=True)
                self.send_response(200); self.end_headers()
        HTTPServer(("", 8080), Telegram).serve_forever()
"""
OLD = ("postgres/db_backup_20200101_000000.sql.gz", "redis/redis_20200101_003000.rdb.gz")
FOREIGN = "postgres/notes.txt"


class Stack:
    def __init__(self, folder: Path):
        self.folder = folder
        root = folder.as_posix()
        for name in ("local/postgres", "local/redis", "remote", "config"):
            (folder / name).mkdir(parents=True)
        (folder / "env").write_text(ENV.format(root=root), encoding="utf-8")
        (folder / "override.yaml").write_text(OVERRIDE.format(root=root, repo=ROOT.as_posix()), encoding="utf-8")

    def compose(self, *args: str, ok: bool = True, **kwargs) -> str:
        result = subprocess.run(
            ["docker", "compose", "-p", "santa-backup-test", "--env-file", str(self.folder / "env"),
             "-f", str(ROOT / "docker-compose_long_polling.yaml"), "-f", str(self.folder / "override.yaml"), *args],
            cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace", **kwargs)
        output = result.stdout + result.stderr
        if ok != (result.returncode == 0):
            raise AssertionError(f"{' '.join(args)}: exit code {result.returncode}\n{output}")
        return output

    def backup(self, *args: str, ok: bool = True) -> str:
        return self.compose("exec", "-T", "backup", "backup", *args, ok=ok)

    def sql(self, query: str) -> str:
        return self.compose("exec", "-T", "db", "psql", "-U", "santa", "-d", "santa", "-Atc", query).strip()

    def redis(self, *args: str) -> str:
        return self.compose("exec", "-T", "-e", "REDISCLI_AUTH=redis-pa$s", "redis", "redis-cli", *args).strip()

    def metrics(self) -> str:
        return self.compose("exec", "-T", "telegram", "python3", "-c",
                            "import urllib.request as r; print(r.urlopen('http://backup:9464/metrics').read().decode())")

    def configure(self, *destinations: dict) -> None:
        text = json.dumps({"times": ["03:00"], "destinations": destinations})
        (self.folder / "config" / "backup.json").write_text(text, encoding="utf-8")

    def files(self, place: str) -> list[str]:
        folder = self.folder / place
        return sorted(p.relative_to(folder).as_posix() for p in folder.glob("*/*"))


def wait(what: str, ready, seconds: int = 90) -> None:
    deadline = time.monotonic() + seconds
    while not ready():
        if time.monotonic() > deadline:
            raise AssertionError(f"did not happen in {seconds} s: {what}")
        time.sleep(2)


def expect(what: str, condition: object) -> None:
    if not condition:
        raise AssertionError(what)
    print(f"  ok  {what}", flush=True)


def scenario(stack: Stack) -> None:
    print("building and starting", flush=True)
    stack.compose("build", "backup", "telegram")
    stack.compose("up", "-d", "--wait", "db", "redis", "storage", "telegram")
    stack.sql("create table users(id int primary key, name text);"
              "insert into users values (1, 'Мороз'), (2, 'Снегурочка');"
              "create table rooms(id int primary key, owner int references users)")
    stack.redis("set", "draw", "one")
    stack.redis("set", "dialog", "two", "EX", "100000")

    stack.compose("up", "-d", "backup")
    wait("the first backup", lambda: (stack.folder / "local" / ".last_backup").exists())
    expect("without backup.json a missed backup is made at the start, into BACKUP_ROOT", len(stack.files("local")) == 2)
    environment = stack.compose("exec", "-T", "backup", "env")
    expect("the metrics tell the time of the last backup",
           "timestamp_seconds 1" in stack.metrics() and 'failed{name="local"} 0' in stack.metrics())
    expect("the encryption key is not passed to the container", "ENCRYPT_SECRET_KEY" not in environment)

    obscured = stack.compose("exec", "-T", "backup", "rclone", "obscure", "storage").strip()
    webdav = {"type": "webdav", "url": "http://storage:8080", "vendor": "other", "user": "santa", "pass": obscured}
    section = "".join(f"{key} = {value}\n" for key, value in webdav.items())
    (stack.folder / "config" / "rclone.conf").write_text(f"[nas]\n{section}", encoding="utf-8")
    direct = {"type": "rclone", "name": "direct", "config": webdav, "path": "direct"}
    from_file = {"type": "rclone", "name": "file", "config_file": "rclone.conf", "remote": "nas:file", "keep_days": 0}
    stack.configure({"type": "local"}, direct, from_file)
    for place in ("local", "remote/direct", "remote/file"):
        for name in (*OLD, FOREIGN):
            path = stack.folder / place / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"old")
    output = stack.backup("check")
    expect("check: both databases and every destination answer", output.count("✅") == 5)
    stack.backup("run")
    expect("the settings of rclone given directly", len(stack.files("remote/direct")) == 3)
    expect("the settings of rclone from a file; keep_days 0 keeps the old copies", len(stack.files("remote/file")) == 5)
    expect("outdated copies are removed, other files are not touched",
           all(FOREIGN in stack.files(p) and not set(OLD) & set(stack.files(p)) for p in ("local", "remote/direct")))

    stack.sql("delete from users where id = 2; create table group_cards(id int references rooms)")
    stack.redis("flushall")
    stack.redis("set", "new", "x")
    # the bot is imitated by a session of psql
    with subprocess.Popen(["docker", "exec", "santa-backup-test-db-1", "psql", "-U", "santa", "-d", "santa", "-c",
                           "select pg_sleep(12)"], stdout=subprocess.DEVNULL) as bot:
        time.sleep(3)
        expect("restoring is refused while the bot is connected",
               "stop it first" in stack.backup("restore", "latest", ok=False))
        bot.wait()
    stack.backup("restore", "latest", "--from", "direct")
    expect("PostgreSQL is restored, a table added later is gone",
           stack.sql("select string_agg(name, ',' order by id) from users") == "Мороз,Снегурочка"
           and stack.sql("select to_regclass('group_cards') is null") == "t")
    expect("Redis is restored", stack.redis("get", "draw") == "one" and stack.redis("dbsize") == "2"
           and int(stack.redis("ttl", "dialog")) > 90000)
    expect("Redis takes writes again", stack.redis("set", "after", "1") == "OK" and
           "role:master" in stack.redis("info", "replication") and
           stack.redis("config", "get", "masterauth").splitlines()[1:] in ([], [""]))
    stack.compose("restart", "redis")
    stack.compose("up", "-d", "--wait", "redis")
    expect("Redis keeps the restored data after a restart",
           stack.redis("get", "draw") == "one" and stack.redis("get", "after") == "1")

    broken = stack.folder / "local" / "postgres" / "db_backup_20990101_000000.sql.gz"
    good = next(p for p in (stack.folder / "local" / "postgres").glob("db_backup_2*.gz") if p != broken)
    broken.write_bytes(good.read_bytes()[:-200])
    stack.backup("restore", "20990101_000000", "--only", "postgres", ok=False)
    expect("a damaged dump is refused and the data stay", stack.sql("select count(*) from users") == "2")
    broken.unlink()

    (stack.folder / "local" / ".last_backup").unlink()
    stack.configure({"type": "local"}, {**direct, "config": {**webdav, "url": "http://nowhere:1"}})
    before = len(stack.files("local"))
    stack.compose("restart", "backup")
    wait("the alert", lambda: "direct:" in stack.compose("logs", "telegram"))
    expect("one destination fails: an alert, the others get their copies", len(stack.files("local")) == before + 2)
    expect("the state of the container shows the failure", "direct" in stack.backup("health", ok=False))
    expect("the metrics show which destination failed",
           'failed{name="direct"} 1' in stack.metrics() and 'failed{name="local"} 0' in stack.metrics())

    (stack.folder / "config" / "backup.json").write_text("{", encoding="utf-8")
    wait("the alert", lambda: "not valid JSON" in stack.compose("logs", "telegram"))
    expect("a broken backup.json: an alert, the container keeps running",
           "not valid JSON" in stack.backup("health", ok=False) and 'failed{name="config"} 1' in stack.metrics())
    account = {"type": "service_account", "client_email": "a@b", "private_key": "x", "private_key_id": "1"}
    (stack.folder / "config" / "gdrive_key.json").write_text(json.dumps(account), encoding="utf-8")
    google = {"type": "google", "shared_drive": "1"}
    ways = {"a file": {"service_account_file": "gdrive_key.json"}, "a value": {"service_account": account}}
    for name, secret in ways.items():
        stack.configure({**google, **secret})
        expect(f"Google, the key as {name}: it reaches rclone, which refuses the false key",
               "private key" in stack.backup("check", ok=False))


def main() -> int:
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        stack = Stack(Path(folder).resolve())
        try:
            scenario(stack)
        except AssertionError as error:
            print(f"FAILED: {error}")
            print(stack.compose("logs", "--tail", "40", "backup", "telegram"))
            return 1
        finally:
            subprocess.run(["docker", "compose", "-p", "santa-backup-test", "down", "-v", "--remove-orphans",
                            "--rmi", "local"],
                           capture_output=True)
    print("The backup container works")
    return 0


if __name__ == "__main__":
    sys.exit(main())
