#!/usr/bin/env bash
set -euo pipefail

: "${REPO_URL:?REPO_URL is required, e.g. https://github.com/<owner>/<repo>}"
RUNNER_NAME="${RUNNER_NAME:-docker-$(hostname)}"
RUNNER_LABELS="${RUNNER_LABELS:-docker,local}"
RUNNER_WORKDIR="${RUNNER_WORKDIR:-_work}"
# With several replicas (--scale) on one shared host folder, every runner needs its own sub-folder:
# a runner cleans _temp and _actions of its work folder, which breaks the jobs of the others.
[ -n "${WORKDIR_PER_RUNNER:-}" ] && RUNNER_WORKDIR="${RUNNER_WORKDIR}/$(hostname)"
REPO_PATH="${REPO_URL#https://github.com/}"

# A token for the GitHub API, valid for one hour. Either pass RUNNER_TOKEN yourself (one-time use),
# or pass ACCESS_TOKEN (a personal access token) and the container asks GitHub for a fresh token each time it starts.
api_token() {                       # api_token registration-token | remove-token
  curl -fsSL -X POST \
    -H "Authorization: Bearer ${ACCESS_TOKEN}" \
    -H "Accept: application/vnd.github+json" \
    "https://api.github.com/repos/${REPO_PATH}/actions/runners/$1" | jq -r .token
}

if [ -z "${RUNNER_TOKEN:-}" ]; then
  : "${ACCESS_TOKEN:?set RUNNER_TOKEN (registration token) or ACCESS_TOKEN (personal access token)}"
  RUNNER_TOKEN="$(api_token registration-token)"
fi

cd /home/runner/actions-runner

ARGS=(--unattended --url "$REPO_URL" --token "$RUNNER_TOKEN"
      --name "$RUNNER_NAME" --labels "$RUNNER_LABELS" --work "$RUNNER_WORKDIR" --replace)
[ -n "${EPHEMERAL:-}" ] && ARGS+=(--ephemeral)
./config.sh "${ARGS[@]}"

cleanup() {                         # deregister the runner when the container stops
  echo "removing the runner from GitHub..."
  if [ -n "${ACCESS_TOKEN:-}" ]; then
    ./config.sh remove --token "$(api_token remove-token)" || true
  else
    ./config.sh remove --token "$RUNNER_TOKEN" || echo "could not remove it: delete the runner in the repository settings"
  fi
}

STOPPED=""
./run.sh &
PID=$!
trap 'STOPPED=1; kill -TERM "$PID" 2>/dev/null || true' TERM INT
wait "$PID" || true
wait "$PID" 2>/dev/null || true
trap - TERM INT

# an ephemeral runner has removed itself after its job; a normal one must be removed here,
# and so must an ephemeral one that was stopped (docker compose down/--force-recreate/--scale) before it ran a job
if [ -z "${EPHEMERAL:-}" ] || [ -n "$STOPPED" ]; then cleanup; fi
