"""Which layer may import which: broken, a rule here says where the code belongs."""
import ast
from pathlib import Path

import pytest
from apscheduler.util import ref_to_obj

ROOT = Path(__file__).resolve().parents[2]

# layer: what it must not import
FORBIDDEN = {
    "app/core": ("app.bot", "app.web", "app.services", "app.runtimes"),
    "app/services": ("app.bot.handlers", "app.bot.views", "app.web", "app.runtimes"),
    "app/web": ("app.bot.handlers", "app.bot.views", "app.runtimes"),
    "app/bot": ("app.web", "app.runtimes"),
    "app/bot/communication": ("app.bot.handlers", "app.bot.views"),
    "app/bot/keyboards": ("app.bot.handlers", "app.bot.views"),
    "app/bot/views": ("app.bot.handlers",),
}


def _imports(path: Path) -> set[str]:
    names = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.ImportFrom) and node.module:
            names |= {f"{node.module}.{alias.name}" for alias in node.names}
        elif isinstance(node, ast.Import):
            names |= {alias.name for alias in node.names}
    return names


@pytest.mark.parametrize("layer", FORBIDDEN)
def test_layers(layer):
    files = list((ROOT / layer).rglob("*.py"))
    assert files
    broken = [f"{path.relative_to(ROOT).as_posix()} imports {name}" for path in files for name in _imports(path)
              if any(name == other or name.startswith(other + ".") for other in FORBIDDEN[layer])]
    assert broken == []


@pytest.mark.parametrize("address", [
    "app.bot.communication.result_mailing:send_result_of_game",
    "app.bot.communication.draw_reminder:send_draw_reminder",
    "app.bot.communication.exchange_reminder:send_exchange_reminder",
    "app.bot.communication.exchange_reminder:send_exchange_followup",
])
def test_stored_jobs_keep_their_address(address):
    """APScheduler keeps it in Redis: a moved function loses the draws and reminders scheduled before the update."""
    assert ref_to_obj(address).__module__ == address.split(":")[0]
