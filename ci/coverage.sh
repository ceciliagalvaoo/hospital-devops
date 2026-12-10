#!/usr/bin/env bash
# ci/coverage.sh: combine the coverage of the unit and integration tests and apply the coverage
# gate of .coveragerc (100 % of the lines and branches of app/). Run it after
# "ci/test.sh unit" and "ci/test.sh integration"; it writes coverage.xml, and adds the table to
# the job summary when it runs in GitHub Actions.
set -euo pipefail
cd "$(dirname "$0")/.."

data=(test-reports/unit.coverage test-reports/integration.coverage)
for file in "${data[@]}"; do
  test -f "$file" || { echo "missing $file: run ci/test.sh ${file%.coverage} first" >&2; exit 1; }
done

export COVERAGE_FILE=test-reports/combined.coverage
python -m coverage combine --keep "${data[@]}"
python -m coverage xml -o coverage.xml --fail-under=0
if [ -n "${GITHUB_STEP_SUMMARY:-}" ]; then
  python -m coverage report --format=markdown --fail-under=0 >> "$GITHUB_STEP_SUMMARY"
fi
python -m coverage report  # fails below fail_under of .coveragerc
