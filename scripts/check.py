"""
Local continuous integration: run every check of the project.

    .venv/Scripts/python scripts/check.py          (Windows)
    .venv/bin/python scripts/check.py              (Linux, macOS)

Options:
    --fast            skip the test suite and the vulnerability audit (needs the network)
    --install-hook    run these checks before every `git push`
                      (writes .git/hooks/pre-push)

Exit code 0 when everything passed, 1 otherwise.
Requires the development dependencies: pip install -r requirements-dev.txt
"""
import argparse
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PYTHON = sys.executable

# alembic's offline mode needs a configuration but no database
OFFLINE_ENV = {
    "TELEGRAM_TOKEN": "123456789:AAHdqTcvCH1vGWJxfSeofSAs0K5PALDsaw0",
    "TELEGRAM_LOGIN": "check_bot",
    "SUPPORT_ACCOUNT": "support",
    "ENCRYPT_SECRET_KEY": "x" * 43 + "=",
    "ROOM_NUMBER_LENGTH": "6",
    "USER_ROOMS_LIMIT": "3",
    "DATABASE_NAME": "santa",
    "DATABASE_USER": "santa",
    "DATABASE_PASSWORD": "santa",
    "DATABASE_HOST": "localhost",
    "DATABASE_PORT": "5432",
    "POOL_SIZE": "1",
    "MAX_OVERFLOW": "0",
    "REDIS_DB": "0",
    "REDIS_HOST": "localhost",
    "REDIS_PORT": "6379",
    "REDIS_PASSWORD": "",
    "DOMAIN_NAME": "example.com",
}

CHECKS = [
    ("Lint (ruff)", [PYTHON, "-m", "ruff", "check", "."], None),
    ("Python files compile",
     [PYTHON, "-m", "compileall", "-q", "app", "migration", "manage.py", "tests", "deploy", "scripts"], None),
    ("Migrations: upgrade SQL renders",
     [PYTHON, "-m", "alembic", "upgrade", "head", "--sql"], OFFLINE_ENV),
    ("Migrations: only one head",
     [PYTHON, "-c",
      "from alembic.config import Config; from alembic.script import ScriptDirectory; "
      "heads = ScriptDirectory.from_config(Config('alembic.ini')).get_heads(); "
      "print('heads:', heads); raise SystemExit(len(heads) != 1)"], None),
    ("Translations: the schema is generated from the dictionary",
     [PYTHON, "scripts/translations.py", "--check"], None),
    ("Setup page: .env.example and docs/settings.md are copied into it",
     [PYTHON, "scripts/setup_page.py", "--check"], None),
    # the coverage must not fall below this number
    ("Test suite (pytest), coverage",
     [PYTHON, "-m", "pytest", "-q", "-p", "no:cacheprovider", "--cov=app", "--cov-report=term:skip-covered",
      "--cov-fail-under=90"], None),
    ("Test suite on PostgreSQL (needs Docker)",
     [PYTHON, "scripts/postgres_tests.py"], None),
    # every installed package, the dependencies of the dependencies included
    ("Dependencies: no known vulnerabilities (pip-audit)",
     [PYTHON, "-m", "pip_audit", "--progress-spinner", "off"], {"PIPAPI_PYTHON_LOCATION": PYTHON}),
]
SLOW = ("pytest", "pip_audit", "scripts/postgres_tests.py")

HOOK = """#!/bin/sh
# installed by scripts/check.py --install-hook
exec "{python}" "{script}"
"""


def run(name: str, command: list[str], extra_env: dict | None) -> bool:
    env = dict(os.environ)
    if extra_env:
        # the real environment wins: only fill what is missing
        env = {**extra_env, **env}
    env["PYTHONIOENCODING"] = "utf-8"
    print(f"--> {name}", flush=True)
    started = time.monotonic()
    result = subprocess.run(command, cwd=ROOT, env=env, capture_output=True, text=True,
                            encoding="utf-8", errors="replace")
    elapsed = time.monotonic() - started
    ok = result.returncode == 0
    if not ok:
        print((result.stdout + result.stderr).rstrip()[-6000:])
    elif "pytest" in command or "scripts/postgres_tests.py" in command:
        print("    " + result.stdout.strip().splitlines()[-1])
    print(f"    {'PASS' if ok else 'FAIL'} ({elapsed:.1f}s)\n", flush=True)
    return ok


def install_hook() -> int:
    hooks = ROOT / ".git" / "hooks"
    if not hooks.is_dir():
        print("Not a git repository: .git/hooks not found")
        return 1
    hook = hooks / "pre-push"
    if hook.exists() and "scripts/check.py" not in hook.read_text(errors="replace"):
        print(f"{hook} already exists and was not written by this script: not touched")
        return 1
    hook.write_text(HOOK.format(python=Path(PYTHON).as_posix(),
                                script=(ROOT / "scripts" / "check.py").as_posix()),
                    newline="\n")
    hook.chmod(0o755)
    print(f"Installed {hook}: the checks run before every git push "
          f"(skip once with git push --no-verify)")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Run all project checks locally.")
    parser.add_argument("--fast", action="store_true", help="skip the test suite and the vulnerability audit")
    parser.add_argument("--install-hook", action="store_true",
                        help="run the checks before every git push")
    args = parser.parse_args()

    if args.install_hook:
        return install_hook()

    checks = [c for c in CHECKS if not (args.fast and any(slow in c[1] for slow in SLOW))]
    failed = [name for name, command, env in checks if not run(name, command, env)]

    print("=" * 60)
    if failed:
        print("FAILED: " + ", ".join(failed))
        return 1
    print(f"All {len(checks)} checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
