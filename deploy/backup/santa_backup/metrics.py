"""/metrics for Prometheus on METRICS_PORT when METRICS_ENABLED is set, as the bot has (app/runtimes/monitoring.py)."""
import os
import threading
from collections.abc import Callable, Iterable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from santa_backup import config
from santa_backup.log import log

# written when a backup of the schedule has reached every destination
DONE_FILE = Path(config.LOCAL_ROOT) / '.last_backup'
# what fails when backup.json has a mistake
CONFIG = 'config'
TEMPLATE = '''\
# HELP santa_backup_last_success_timestamp_seconds When a daily backup last reached every destination, 0: never
# TYPE santa_backup_last_success_timestamp_seconds gauge
santa_backup_last_success_timestamp_seconds {last}
# HELP santa_backup_failed 1: the last attempt failed for this database, destination or backup.json (config)
# TYPE santa_backup_failed gauge
'''


def render(failed: Iterable[str], names: Iterable[str], done_file: Path = DONE_FILE) -> str:
    try:
        last = done_file.stat().st_mtime
    except OSError:
        last = 0
    failed = set(failed)
    lines = [f'santa_backup_failed{{name="{_escaped(name)}"}} {int(name in failed)}\n'
             for name in sorted({*names, *failed})]
    return TEMPLATE.format(last=last) + ''.join(lines)


def _escaped(name: str) -> str:
    return name.replace('\\', '\\\\').replace('"', '\\"').replace('\n', ' ')


def _names() -> list[str]:
    try:
        return [CONFIG, 'postgres', 'redis', *(destination.name for destination in config.load().destinations)]
    except config.ConfigError:
        return [CONFIG, 'postgres', 'redis']


def serve(failed: Callable[[], Iterable[str]]) -> None:
    if os.getenv('METRICS_ENABLED', '').strip().lower() not in ('1', 'true', 'yes'):
        return

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            if self.path != '/metrics':
                return self.send_error(404)
            body = render(failed(), _names()).encode()
            self.send_response(200)
            self.send_header('Content-Type', 'text/plain; version=0.0.4; charset=utf-8')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args) -> None:
            pass

    port = int(os.getenv('METRICS_PORT') or 9464)
    threading.Thread(target=ThreadingHTTPServer(('', port), Handler).serve_forever, daemon=True).start()
    log(f'Metrics: /metrics on the port {port}')
