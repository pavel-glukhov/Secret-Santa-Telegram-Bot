"""
End-to-end tests: the bot in its container with real PostgreSQL and Redis,
Telegram emulated (see e2e/README.md).

    python scripts/e2e.py setup          .env.e2e with generated passwords (once)
    python scripts/e2e.py up             build and start the e2e stack, wait until healthy
    python scripts/e2e.py test [args]    run the e2e tests (pytest arguments may follow)
    python scripts/e2e.py run [args]     a clean stack (its data deleted), then test
    python scripts/e2e.py load [args]    a clean stack, then the scenario of many rooms (e2e/load)
    python scripts/e2e.py broadcast [args]  a clean stack, then a broadcast to 150 users (e2e/broadcast)
    python scripts/e2e.py logs           the bot log
    python scripts/e2e.py down [-v]      stop the stack (-v: delete its data too)
"""
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PYTHON = sys.executable
COMPOSE = ["docker", "compose", "-f", str(ROOT / "e2e" / "docker-compose.yaml"),
           "--env-file", str(ROOT / ".env.e2e")]
HEALTHY_TIMEOUT = 180
# scenarios that count every user of the database: each on a clean stack of its own
OWN_STACK = ("load", "broadcast")


def run(command: list[str]) -> int:
    return subprocess.call(command, cwd=ROOT)


def require_env() -> None:
    env_file = ROOT / ".env.e2e"
    if not env_file.exists() or "TELEGRAM_API_SERVER" not in env_file.read_text(encoding="utf-8"):
        sys.exit("Run first: python scripts/e2e.py setup")


def backend_status() -> str:
    result = subprocess.run(COMPOSE + ["ps", "backend", "--format", "{{.Status}}"],
                            cwd=ROOT, capture_output=True, text=True)
    return result.stdout.strip()


def up() -> int:
    require_env()
    if code := run(COMPOSE + ["up", "-d", "--build", "--force-recreate"]):
        return code
    deadline = time.monotonic() + HEALTHY_TIMEOUT
    while time.monotonic() < deadline:
        status = backend_status()
        if "(healthy)" in status:
            print(f"The e2e bot is up: {status}")
            return 0
        if not status.startswith("Up"):
            print(f"The e2e bot is not running: {status or 'no container'}")
            run(COMPOSE + ["logs", "--tail", "40", "backend"])
            return 1
        time.sleep(3)
    print(f"The e2e bot did not become healthy in {HEALTHY_TIMEOUT} s")
    run(COMPOSE + ["logs", "--tail", "40", "backend"])
    return 1


def test(args: list[str]) -> int:
    require_env()
    # the scenarios of many rooms and of the big broadcast need a stack of their own: `load`, `broadcast`
    return run([PYTHON, "-m", "pytest", "-c", str(ROOT / "e2e" / "pytest.ini"), str(ROOT / "e2e"),
                *(arg for name in OWN_STACK for arg in ("--ignore", str(ROOT / "e2e" / name))), *args])


def scenario(name: str, args: list[str]) -> int:
    require_env()
    return run([PYTHON, "-m", "pytest", "-c", str(ROOT / "e2e" / "pytest.ini"), str(ROOT / "e2e" / name), *args])


def main() -> int:
    if len(sys.argv) < 2 or sys.argv[1] in ("-h", "--help"):
        print(__doc__)
        return 0
    command, args = sys.argv[1], sys.argv[2:]
    if command == "setup":
        return run([PYTHON, str(ROOT / "e2e" / "setup.py")])
    if command == "up":
        return up()
    if command == "test":
        return test(args)
    if command == "run":
        run(COMPOSE + ["down", "-v"])
        return up() or test(args)
    if command in OWN_STACK:
        run(COMPOSE + ["down", "-v"])
        return up() or scenario(command, args)
    if command == "logs":
        return run(COMPOSE + ["logs", "--tail", "100", "backend"])
    if command == "down":
        return run(COMPOSE + ["down", *(["-v"] if "-v" in args else [])])
    print(__doc__)
    return 2


if __name__ == "__main__":
    os.chdir(ROOT)
    sys.exit(main())
