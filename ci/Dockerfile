# The machine of a CI job (ci/README.md): Python of the bot's own Dockerfile, git and the
# dependencies. Built by scripts/ci.py setup from the root of the repository. A job installs
# the requirements again, so a changed file is checked without a new image; it is only slower.
FROM python:3.14.11-slim

ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1 PIP_ROOT_USER_ACTION=ignore

RUN apt-get update \
    && apt-get install -y --no-install-recommends git \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt requirements-dev.txt /tmp/requirements/
RUN pip install -r /tmp/requirements/requirements-dev.txt

# instead of actions/checkout: no Node.js and no download from GitHub in every job
COPY ci/checkout.sh /usr/local/bin/ci-checkout
RUN chmod +x /usr/local/bin/ci-checkout
