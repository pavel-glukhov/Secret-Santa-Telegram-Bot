"""
The tests on a real PostgreSQL: a temporary server in Docker, removed at the
end. SQLite, which the tests use by default, forgives what PostgreSQL refuses
(a number larger than the column, for example).

    python scripts/postgres_tests.py [pytest arguments]
"""
import os
import subprocess
import sys
import time
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
IMAGE = "postgres:18.7"
START_TIMEOUT = 60


def docker(*args: str, check: bool = True) -> str:
    result = subprocess.run(["docker", *args], capture_output=True, text=True, check=False)
    if check and result.returncode:
        sys.exit(f"docker {args[0]}: {result.stderr.strip()}")
    return result.stdout.strip()


def wait_until_ready(name: str) -> None:
    deadline = time.monotonic() + START_TIMEOUT
    while time.monotonic() < deadline:
        # over TCP: the temporary server of the image's first start listens on the socket only
        ready = subprocess.run(["docker", "exec", name, "pg_isready", "-h", "127.0.0.1", "-U", "santa"],
                               capture_output=True, check=False)
        if ready.returncode == 0:
            return
        time.sleep(0.5)
    sys.exit("PostgreSQL did not start")


def main() -> int:
    name = f"santa-test-{uuid.uuid4().hex[:8]}"
    docker("run", "-d", "--rm", "--name", name, "-e", "POSTGRES_USER=santa", "-e", "POSTGRES_PASSWORD=santa",
           "-e", "POSTGRES_DB=santa_test", "-p", "127.0.0.1::5432", "--tmpfs", "/var/lib/postgresql",
           IMAGE, "-c", "fsync=off")
    try:
        wait_until_ready(name)
        port = docker("port", name, "5432/tcp").splitlines()[0].rsplit(":", 1)[1]
        env = {**os.environ, "TEST_POSTGRES_URL": f"postgresql+asyncpg://santa:santa@127.0.0.1:{port}/santa_test"}
        return subprocess.call([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", *sys.argv[1:]],
                               cwd=ROOT, env=env)
    finally:
        docker("rm", "-f", name, check=False)


if __name__ == "__main__":
    sys.exit(main())
