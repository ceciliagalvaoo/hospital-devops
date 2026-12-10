#!/usr/bin/env bash
# ci/container.sh <start|logs|stop>: run the application image as a container for the
# end-to-end tests, the same way on a computer and in CI (Lab 10, #310).
#
#   start   starts IMAGE (default hospital-devops:local) as the container hospital-e2e on the
#           host network, listening on 127.0.0.1:PORT (default 8000) only, against the test
#           database TEST_DATABASE_URL (default: the test-db service of docker-compose.yml),
#           waits until /health answers 200 and prints BASE_URL=http://127.0.0.1:PORT.
#           It refuses a port that already answers (another application would be tested), and
#           prints the container log and fails if the container stops or never becomes healthy.
#   logs    prints the container log
#   stop    removes the container
#
# Then: BASE_URL=http://127.0.0.1:8000 ci/test.sh e2e (with PORT, that port). The tests and the container share the
# test database: the tests create and check their data there, and the container serves it.
set -euo pipefail

name=hospital-e2e
port="${PORT:-8000}"
base_url="http://127.0.0.1:$port"
timeout_seconds=60

status() { curl --silent --output /dev/null --write-out '%{http_code}' "$base_url/health" || true; }

case "${1:?usage: ci/container.sh <start|logs|stop>}" in
  start)
    docker rm --force "$name" >/dev/null 2>&1 || true
    if [ "$(status)" != 000 ]; then
      echo "another application already answers on $base_url: stop it or choose a PORT" >&2
      exit 1
    fi
    # The image's own server, bound to the loopback interface and PORT instead of 0.0.0.0:8000,
    # because the host network shares the computer's ports.
    docker run --detach --name "$name" --network host \
      --env DATABASE_URL="${TEST_DATABASE_URL:-postgresql+psycopg://hospital_test:hospital_test@127.0.0.1:5433/hospital_test}" \
      --env SESSION_COOKIE_SECURE=false \
      "${IMAGE:-hospital-devops:local}" \
      uvicorn app.main:app --host 127.0.0.1 --port "$port" >/dev/null
    for _ in $(seq "$timeout_seconds"); do
      if [ "$(docker inspect --format '{{.State.Running}}' "$name")" != true ]; then
        echo "the container stopped" >&2
        break
      fi
      if [ "$(status)" = 200 ]; then
        echo "BASE_URL=$base_url"
        exit 0
      fi
      sleep 1
    done
    echo "the container did not answer 200 on $base_url/health" >&2
    docker logs "$name" >&2
    exit 1
    ;;
  logs)
    docker logs "$name"
    ;;
  stop)
    docker rm --force "$name" >/dev/null 2>&1 || true
    ;;
  *)
    echo "usage: ci/container.sh <start|logs|stop>" >&2
    exit 2
    ;;
esac
