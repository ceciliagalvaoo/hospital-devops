#!/usr/bin/env bash
# probe.sh [url] [requests] [delay-seconds]
# A "user" that sends requests one after another during a deployment, as in Lab 9. Each line
# is the HTTP status of one request ("000" when nothing answered), followed by the environment
# that answered when a blue-green router says it (X-Environment), so the summary shows how many
# requests were served, failed or not answered, and by which environment.
URL="${1:-http://localhost:8100/health}"
N="${2:-300}"
DELAY="${3:-0.1}"
LOG="${PROBE_LOG:-probe.log}"
: > "$LOG"

for _ in $(seq 1 "$N"); do
  curl -s -m 2 -o /dev/null -w '%{http_code} %header{x-environment}\n' "$URL" 2>/dev/null \
    | sed 's/ $//' | tee -a "$LOG" || true
  sleep "$DELAY"
done

echo "--- summary (status: count; 000 = no answer) ---"
sort "$LOG" | uniq -c | sort -rn
