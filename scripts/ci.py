"""
The local CI: a Forgejo server on this machine and a runner for this
repository (see ci/README.md).

    python scripts/ci.py setup          the job image, the repository, the runner, git remote "local" (once)
    python scripts/ci.py run            push the current branch to the CI, wait for the result
    python scripts/ci.py status         the last runs and their jobs
    python scripts/ci.py log <job id>   the log of a job
    python scripts/ci.py down [-v]      stop the runner (-v: delete its registration too)

FORGEJO_URL (http://localhost:3000) is the server. The access token is taken
from FORGEJO_TOKEN or from git's credential helper; it is not stored here.
"""
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
URL = os.environ.get("FORGEJO_URL", "http://localhost:3000").rstrip("/")
# the same server from a container
INNER_URL = URL.replace("://localhost", "://host.docker.internal").replace("://127.0.0.1", "://host.docker.internal")
REPO = os.environ.get("FORGEJO_REPO", "secret-santa-bot")
REMOTE = "local"
IMAGE = "santa-ci:python-3.14"
RUNNER = "santa"
COMPOSE = ["docker", "compose", "-f", str(ROOT / "ci" / "docker-compose.yaml")]
UNFINISHED = ("waiting", "running", "blocked", "pending", "unknown")
RUN_TIMEOUT = 30 * 60


def output(command: list[str], **kwargs) -> str:
    result = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, encoding="utf-8", **kwargs)
    if result.returncode:
        sys.exit(f"{' '.join(command[:3])}: {result.stderr.strip()}")
    return result.stdout.strip()


def call(command: list[str], **kwargs) -> None:
    if code := subprocess.call(command, cwd=ROOT, **kwargs):
        sys.exit(code)


def access_token() -> str:
    if token := os.environ.get("FORGEJO_TOKEN"):
        return token
    scheme, host = URL.split("://")
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never"}
    result = subprocess.run(["git", "-c", f"credential.{URL}.provider=generic", "credential", "fill"], cwd=ROOT,
                            input=f"protocol={scheme}\nhost={host}\n\n", capture_output=True, text=True, env=env)
    for line in result.stdout.splitlines():
        if line.startswith("password="):
            return line.removeprefix("password=")
    sys.exit(f"No access to {URL}: set FORGEJO_TOKEN (Forgejo: Settings, Applications)")


def api(method: str, path: str, body: dict | None = None):
    """The answer of the API: JSON, or the text of a log; None for 404."""
    request = urllib.request.Request(
        f"{URL}/api/v1{path}", method=method, data=json.dumps(body).encode() if body is not None else None,
        headers={"Authorization": f"token {access_token()}", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            content = response.read().decode("utf-8", errors="replace")
            is_json = "json" in response.headers.get("Content-Type", "")
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        sys.exit(f"{method} {path}: {e.code} {e.read().decode(errors='replace')[:300]}")
    except urllib.error.URLError as e:
        sys.exit(f"Forgejo does not answer at {URL}: {e.reason}")
    return json.loads(content) if is_json and content else content


def repository() -> str:
    return f"/repos/{api('GET', '/user')['login']}/{REPO}"


def setup() -> None:
    print("== job image", flush=True)
    call(["docker", "build", "-q", "-t", IMAGE, "-f", "ci/Dockerfile", "."])

    print("== repository", flush=True)
    repo = repository()
    if api("GET", repo) is None:
        api("POST", "/user/repos", {"name": REPO, "private": True, "default_branch": "main",
                                    "description": "Local CI of the Secret Santa bot"})

    print("== runner", flush=True)
    configured = subprocess.run([*COMPOSE, "run", "--rm", "--no-deps", "-T", "--entrypoint", "sh", "runner",
                                 "-c", "test -s /data/config.yaml"], cwd=ROOT, capture_output=True).returncode == 0
    if not configured:
        runner = api("POST", f"{repo}/actions/runners", {"name": RUNNER, "description": "scripts/ci.py"})
        config = (ROOT / "ci" / "runner-config.yaml").read_text(encoding="utf-8") + "\n".join([
            "", "server:", "  connections:", "    local:", f"      url: {INNER_URL}/",
            f"      uuid: {runner['uuid']}", f"      token: {runner['token']}", ""])
        output([*COMPOSE, "run", "--rm", "--no-deps", "-T", "--entrypoint", "sh", "runner",
                "-c", "umask 077; cat > /data/config.yaml"], input=config)
    call([*COMPOSE, "up", "-d", "runner"])

    print("== git remote", REMOTE, flush=True)
    remote = f"{URL}/{repo.removeprefix('/repos/')}.git"
    known = subprocess.run(["git", "remote", "get-url", REMOTE], cwd=ROOT, capture_output=True).returncode == 0
    output(["git", "remote", "set-url" if known else "add", REMOTE, remote])
    output(["git", "config", f"credential.{URL}.provider", "generic"])
    print(f"\nReady: python scripts/ci.py run\n{remote.removesuffix('.git')}/actions")


def runs(repo: str, limit: int = 5) -> list[dict]:
    # Forgejo takes limit only together with page
    found = api("GET", f"{repo}/actions/runs?page=1&limit={limit}")
    return found["workflow_runs"] or [] if found else []


def show(repo: str, run: dict) -> None:
    print(f"run {run['id']}  {run['status']}  {run['prettyref']}  {run['commit_sha'][:8]}  {run['title']}")
    for job in api("GET", f"{repo}/actions/runs/{run['id']}/jobs") or []:
        print(f"  {job['id']:>6}  {job['status']:<9} {job['name']}")


def status() -> None:
    repo = repository()
    for run in runs(repo):
        show(repo, run)


def push_and_wait() -> int:
    repo = repository()
    commit = output(["git", "rev-parse", "HEAD"])
    branch = output(["git", "rev-parse", "--abbrev-ref", "HEAD"])
    if output(["git", "status", "--porcelain"]):
        print("Not committed changes are not checked: the CI takes the last commit")
    call(["git", "push", "--force-with-lease", REMOTE, f"HEAD:refs/heads/{branch}"])
    deadline = time.monotonic() + RUN_TIMEOUT
    while time.monotonic() < deadline:
        run = next((run for run in runs(repo, 20) if run["commit_sha"] == commit), None)
        if run and run["status"] not in UNFINISHED:
            show(repo, run)
            return 0 if run["status"] == "success" else 1
        time.sleep(5)
    print("The run did not finish in time, see: python scripts/ci.py status")
    return 1


def main() -> int:
    command, args = (sys.argv[1], sys.argv[2:]) if len(sys.argv) > 1 else ("", [])
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if command == "setup":
        setup()
    elif command == "run":
        return push_and_wait()
    elif command == "status":
        status()
    elif command == "log" and len(args) == 1 and args[0].isdigit():
        print(api("GET", f"{repository()}/actions/jobs/{args[0]}/logs") or "No such job")
    elif command == "down" and args in ([], ["-v"]):
        call([*COMPOSE, "down", *args])
    else:
        print(__doc__)
        return 0 if command in ("", "-h", "--help") else 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
