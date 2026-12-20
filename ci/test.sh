#!/usr/bin/env bash
# ci/test.sh <unit|integration|e2e|smoke|published> [pytest options]: run one level of tests,
# the same way on a computer and in CI. JUnit reports go to test-reports/<level>.xml.
#
#   unit          tests that need no database (pure rules, pages with a fake session, the
#                 workflow contract); coverage data in test-reports/unit.coverage
#   integration   tests that use the PostgreSQL test database (TEST_DATABASE_URL, or the
#                 test-db service of docker-compose.yml); coverage data in test-reports/integration.coverage
#   e2e           Playwright browser tests, against BASE_URL when it is set (the running
#                 container, see ci/container.sh), otherwise against a server started in the test
#                 process. E2E_BROWSER chooses the browser (chromium by default; it must be
#                 installed) and E2E_MARKER the tests (every e2e test by default, for example
#                 "e2e and ui_smoke"). Reports per browser: test-reports/e2e-<browser>.xml and
#                 .html; the screenshot, video and trace of failed tests in test-results/<browser>/
#   smoke         container smoke tests and black-box journeys against SMOKE_IMAGE (needs Docker)
#   published     checks of the image PUBLISHED_IMAGE pulled from the registry (needs Docker)
#
# The coverage gate (100 % of app/) applies to unit and integration together: ci/coverage.sh.
set -euo pipefail
cd "$(dirname "$0")/.."

usage="usage: ci/test.sh <unit|integration|e2e|smoke|published> [pytest options]"
level="${1:?$usage}"
shift
mkdir -p test-reports
report="--junitxml=test-reports/$level.xml"

case "$level" in
  unit | integration)
    if [ "$level" = unit ]; then marker="not integration"; else marker="integration"; fi
    COVERAGE_FILE="test-reports/$level.coverage" python -m coverage run -m pytest -v \
      -m "$marker and not smoke and not e2e and not published" "$report" "$@"
    ;;
  e2e)
    browser="${E2E_BROWSER:-chromium}"
    echo "end-to-end tests in $browser against ${BASE_URL:-a server started in the test process}"
    python -m pytest -v -m "${E2E_MARKER:-e2e}" --browser "$browser" \
      --screenshot only-on-failure --video retain-on-failure --tracing retain-on-failure \
      --output "test-results/$browser" --junitxml="test-reports/e2e-$browser.xml" \
      --html="test-reports/e2e-$browser.html" --self-contained-html "$@"
    ;;
  smoke)
    : "${SMOKE_IMAGE:?set SMOKE_IMAGE to the image to test, for example hospital-devops:local}"
    python -m pytest -v -m smoke "$report" "$@"
    ;;
  published)
    : "${PUBLISHED_IMAGE:?set PUBLISHED_IMAGE to the published image to check}"
    python -m pytest -v -m published "$report" "$@"
    ;;
  *)
    echo "unknown test level: $level ($usage)" >&2
    exit 2
    ;;
esac
