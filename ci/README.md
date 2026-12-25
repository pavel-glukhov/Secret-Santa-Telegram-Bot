# Local CI

Every push to the git remote `local` is checked on this machine: a Forgejo server (it shows the runs and the logs)
and a runner of this repository in Docker. It is for development and tests only: it publishes and deploys nothing,
GitHub stays the main repository.

| Job of `.forgejo/workflows/ci.yml` | What |
|--|--|
| Lint, compile, migrations | `python scripts/check.py --fast` |
| Tests, coverage | the test suite, at least 90% covered |
| Tests on PostgreSQL | the same tests on PostgreSQL 18, and the migrations |
| Dependencies without known vulnerabilities | `pip-audit` |

The jobs run on Python 3.14, as the Docker image of the bot, while a local environment may be older. The e2e tests
start containers of their own and are run by hand: `python scripts/e2e.py run`.

## First start

A Forgejo server with Actions must run on this machine (`FORGEJO_URL`, `http://localhost:3000` by default). The
access token is taken from `FORGEJO_TOKEN` or from git's credential helper, and is not stored by the script.

```bash
python scripts/ci.py setup
```

It builds the image of the jobs, creates a private repository `secret-santa-bot` on the server, registers the runner
for that repository only, starts it, and adds the git remote `local`. It can be run again: what exists stays. Run it
after a change of `ci/` or of the requirements to renew the image; without it the jobs only take longer.

## Every day

```bash
python scripts/ci.py run            # push the current branch and wait for the result
python scripts/ci.py status         # the last runs and their jobs
python scripts/ci.py log <job id>
python scripts/ci.py down           # stop the runner; setup starts it again
```

Only commits are checked. `down -v` deletes the registration of the runner as well: remove the old runner in the
settings of the repository on the server, then run `setup`.

## Safety

The runner has the Docker socket of this machine, it starts a container for every job. The jobs do not get the
socket, and each has a network of its own. The runner takes only the jobs of this repository with the label `santa`,
so other repositories and runners of the same server are not affected.
