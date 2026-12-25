#!/bin/sh
# The commit of the run, into the working directory of the job (a private repository:
# TOKEN is the token of the job, it ends with it).
set -eu
git init -q .
git -c "http.extraHeader=Authorization: token $TOKEN" \
    fetch -q --depth=1 "$GITHUB_SERVER_URL/$GITHUB_REPOSITORY.git" "$GITHUB_SHA"
git checkout -q FETCH_HEAD
git log -1 --format='%h %s'
