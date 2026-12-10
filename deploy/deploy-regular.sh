#!/usr/bin/env bash
# deploy-regular.sh <version> [test|prod]
#
# Environment: ENV_FILE, the settings of the environment (default ../.env, the repository's;
# the release bundle of #312 sets it to the .env next to the script), and IMAGE (default the
# image in GHCR).
#
# Regular deployment (Lab 9, Task 7): stop the running version and start <version> of the image
# published to GHCR in the environment, after applying its migrations. The deployment is
# verified with the container's health check and a smoke test; when the verification fails,
# the previous version is deployed again. The deployed version is recorded in
# deploy/.deployed-<environment>.
set -euo pipefail
cd "$(dirname "$0")"
source ./lib.sh

NEW="${1:?usage: deploy-regular.sh <version> [test|prod]}"
ENVNAME="${2:-prod}"
PORT="$(port_of "$ENVNAME")"
export PORT
PROJECT="hospital-$ENVNAME"                   # the Compose project is the environment
STATE=".deployed-$ENVNAME"                    # the deployment record
PREVIOUS="$(cat "$STATE" 2>/dev/null || true)"
ENV_FILE="${ENV_FILE:-../.env}"
COMPOSE=(docker compose --project-name "$PROJECT" --env-file "$ENV_FILE" --file compose.yml)

deploy() {
  VERSION="$1" "${COMPOSE[@]}" up --detach --quiet-pull
}

verified() {
  local container
  container="$(VERSION="$1" "${COMPOSE[@]}" ps --quiet app)"
  [ -n "$container" ] && wait_healthy "$container" 60 && smoke "http://localhost:$PORT" 10
}

echo "[$ENVNAME] deploying $NEW (currently: ${PREVIOUS:-nothing}) on http://localhost:$PORT"
if deploy "$NEW" && verified "$NEW"; then
  echo "$NEW" > "$STATE"
  echo "[$ENVNAME] $NEW is live on http://localhost:$PORT"
  exit 0
fi

echo "[$ENVNAME] verification FAILED for $NEW" >&2
if [ -n "$PREVIOUS" ]; then
  echo "[$ENVNAME] rolling back to $PREVIOUS" >&2
  if deploy "$PREVIOUS" && verified "$PREVIOUS"; then
    echo "[$ENVNAME] $PREVIOUS is live again" >&2
  else
    echo "[$ENVNAME] the rollback to $PREVIOUS FAILED: see deploy/README.md" >&2
  fi
fi
exit 1
