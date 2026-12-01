#!/usr/bin/env bash
# switch.sh <blue|green>: send all the traffic of the router to one environment.
#
# The router configuration is rewritten and nginx reloaded. A reload is graceful: new workers
# take the new configuration, and the old workers finish the requests already in progress.
set -euo pipefail
cd "$(dirname "$0")"
TARGET="${1:?usage: switch.sh blue|green}"
case "$TARGET" in blue|green) ;; *) echo "usage: switch.sh blue|green" >&2; exit 1 ;; esac

mkdir -p router
cat > router/default.conf <<CONF
upstream live { server ${TARGET}:8000; }

server {
  listen 80;
  location / {
    proxy_pass http://live;
    proxy_set_header Host \$http_host;              # the application checks the origin of forms
    proxy_set_header X-Forwarded-For \$proxy_add_x_forwarded_for;
    add_header X-Environment ${TARGET} always;      # which environment answered
  }
}
CONF

if [ -n "$(docker compose --project-name hospital-bluegreen ps --quiet router 2>/dev/null)" ]; then
  docker compose --project-name hospital-bluegreen exec -T router nginx -t -q
  docker compose --project-name hospital-bluegreen exec -T router nginx -s reload
fi
echo "$TARGET" > .live
echo "live environment: $TARGET"
