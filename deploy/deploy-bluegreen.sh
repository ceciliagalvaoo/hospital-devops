#!/usr/bin/env bash
# deploy-bluegreen.sh init <version> | <version> | status | down
#
# Blue-green deployment (Lab 9, Task 7, #290). The new version is deployed to the idle
# environment after its migrations, tested through its own port while users still reach the
# live environment, and only then does the router switch all the traffic. Nothing changes for
# users until the switch; the rollback is `deploy/switch.sh <previous>`, while the previous
# environment keeps running.
set -euo pipefail
cd "$(dirname "$0")"
source ./lib.sh

PROJECT=hospital-bluegreen
VERSIONS=.bluegreen.env          # BLUE_VERSION and GREEN_VERSION: what each environment runs
compose() { docker compose --project-name "$PROJECT" --env-file ../.env --env-file "$VERSIONS" --file bluegreen.yml "$@"; }
port_of_color() { [ "$1" = blue ] && echo 8111 || echo 8112; }

set_version() {                  # set_version <BLUE|GREEN> <version>
  touch "$VERSIONS"
  { grep -v "^$1_VERSION=" "$VERSIONS" || true; echo "$1_VERSION=$2"; } > "$VERSIONS.tmp"
  mv "$VERSIONS.tmp" "$VERSIONS"
}

migrate() {                      # migrate <version>: the migrations of the version, before it serves
  MIGRATE_VERSION="$1" compose --profile migrate run --rm --quiet-pull migrate
}

init() {
  local version="${1:?usage: deploy-bluegreen.sh init <version>}"
  set_version BLUE "$version"
  set_version GREEN "$version"
  ./switch.sh blue > /dev/null
  migrate "$version"
  compose up --detach --wait --quiet-pull
  smoke "http://localhost:8110" 10
  echo "blue and green run $version; blue is live on http://localhost:8110"
}

deploy() {
  local new="$1" live idle
  live="$(cat .live 2>/dev/null || echo blue)"
  if [ "$live" = blue ]; then idle=green; else idle=blue; fi
  echo "live: $live   idle: $idle   deploying $new to $idle"

  migrate "$new"                                               # 1. schema (expand only)
  set_version "$(echo "$idle" | tr 'a-z' 'A-Z')" "$new"
  compose up --detach --no-deps --quiet-pull "$idle"           # 2. the idle environment
  if ! wait_healthy "$(compose ps --quiet "$idle")" 60; then  # 3. is it ready?
    echo "!! $idle did not become healthy. Nothing was switched: $live is still live." >&2
    exit 1
  fi
  if ! smoke "http://localhost:$(port_of_color "$idle")" 10; then   # 4. tested directly
    echo "!! the smoke test of $idle failed. Nothing was switched: $live is still live." >&2
    exit 1
  fi
  ./switch.sh "$idle"                                          # 5. the switch
  echo "rollback is one command:  deploy/switch.sh $live"
}

case "${1:-}" in
  init)   shift; init "$@" ;;
  status) echo "live: $(cat .live 2>/dev/null || echo none)"; cat "$VERSIONS" 2>/dev/null ;;
  # down also works without the records of this folder (a clean checkout removes them, #350):
  # Compose needs every variable to read the file, not to remove the project's containers.
  down)   BLUE_VERSION=down GREEN_VERSION=down POSTGRES_DB=down POSTGRES_USER=down POSTGRES_PASSWORD=down CSRF_SECRET=down \
            docker compose --project-name "$PROJECT" --file bluegreen.yml down --volumes --remove-orphans
          rm -f .live "$VERSIONS" router/default.conf ;;
  ""|-*)  echo "usage: deploy-bluegreen.sh init <version> | <version> | status | down" >&2; exit 1 ;;
  *)      deploy "$1" ;;
esac
