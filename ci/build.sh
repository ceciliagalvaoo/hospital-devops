#!/usr/bin/env bash
# ci/build.sh [image]: build the application, the same way on a computer and in CI.
#
#   ci/build.sh         install the pinned dependencies, byte-compile every module (a syntax
#                       error fails here) and import the application (a broken import or a
#                       missing dependency fails here). Python has no separate compile step.
#   ci/build.sh image   build the Docker image, labelled with VERSION and VCS_REF, as IMAGE_TAG.
#
# Environment: VERSION (default 0.0.0), VCS_REF (default the current commit),
# IMAGE_TAG (default hospital-devops:local).
set -euo pipefail
cd "$(dirname "$0")/.."

case "${1:-app}" in
  app)
    python -m pip install --disable-pip-version-check --quiet -r requirements-dev.txt
    python -m pip check
    python -m compileall -q app migrations scripts tests
    python -c "import app.main"
    echo "build: ok (version ${VERSION:-0.0.0})"
    ;;
  image)
    docker build \
      --build-arg APP_VERSION="${VERSION:-0.0.0}" \
      --build-arg VCS_REF="${VCS_REF:-$(git rev-parse HEAD)}" \
      --tag "${IMAGE_TAG:-hospital-devops:local}" \
      .
    ;;
  *)
    echo "usage: ci/build.sh [image]" >&2
    exit 2
    ;;
esac
