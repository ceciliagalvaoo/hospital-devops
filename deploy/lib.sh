# Helpers shared by the deployment scripts (source this file, do not run it).

# wait_healthy CONTAINER [TIMEOUT-SECONDS]: wait until the container's health check is healthy.
wait_healthy() {
  local container="$1" timeout="${2:-60}" status
  for _ in $(seq 1 "$timeout"); do
    status="$(docker inspect --format '{{.State.Health.Status}}' "$container" 2>/dev/null || echo none)"
    [ "$status" = healthy ] && return 0
    sleep 1
  done
  return 1
}

# smoke BASE-URL [COUNT]: COUNT requests to /health and to /login, every one must return 200.
smoke() {
  local url="$1" count="${2:-10}"
  for _ in $(seq 1 "$count"); do
    curl -fsS -m 2 -o /dev/null "$url/health" || return 1
    curl -fsS -m 2 -o /dev/null "$url/login" || return 1
  done
}

# port_of ENVIRONMENT: the host port of an environment.
port_of() {
  case "$1" in
    prod) echo 8100 ;;
    test) echo 8101 ;;
    *) echo "unknown environment: $1 (use test or prod)" >&2; return 1 ;;
  esac
}
