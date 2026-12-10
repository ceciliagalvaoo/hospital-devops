# CI/CD pipeline

This page is the design of the pipeline of the Hospital Management System (Lab 10). The pipeline is built in steps: #309 organizes its commands as scripts and splits continuous integration into stages (Tasks 0 and 1), and #310 runs the end-to-end tests against the container of the image built for the commit (Task 2). Secrets and environments (#311), the reusable deployment workflow (#312), the drills (#313) and the full documentation (#314) follow. Until then, [development/ci.md](development/ci.md) describes every job, [versioning.md](versioning.md) the versions and channels, [publishing.md](publishing.md) the registry, and [deployment.md](deployment.md) the environments.

## 1. The commands, as scripts

The workflow only orders the jobs; every build and test command is a script of `ci/`, so the same command runs on a computer and in CI, and a failing job can be reproduced locally without pushing.

| Script | What it does | Jobs |
| --- | --- | --- |
| `ci/build.sh` | installs the pinned dependencies (`requirements-dev.txt`), runs `pip check`, byte-compiles `app/`, `migrations/`, `scripts/` and `tests/`, and imports the application. Python has no separate compile step: a syntax error, a broken import or a missing dependency fails here | `Build`, and every job that needs the dependencies |
| `ci/build.sh image` | builds the Docker image with the labels `VERSION` and `VCS_REF`, named `IMAGE_TAG` (default `hospital-devops:local`) | `Container` |
| `ci/test.sh unit` | the tests that need no database: rules, pages with a fake session, the image metadata and the workflow contract; records coverage data | `Unit tests` |
| `ci/test.sh integration` | the tests that use the PostgreSQL test database (every test that uses the `db_engine` fixture is marked `integration` in `tests/conftest.py`); records coverage data | `Integration tests` |
| `ci/coverage.sh` | combines the coverage data of the two levels and applies the coverage gate of `.coveragerc` (100 % of the lines and branches of `app/`) | `Coverage` |
| `ci/container.sh start` | starts the image as a container on the loopback interface (`PORT`, default 8000) against the test database, waits until `/health` answers 200 and prints `BASE_URL`. It refuses a port where another application already answers, and fails with the container log if the container stops or never becomes healthy. `logs` and `stop` print the log and remove the container | `E2E` |
| `ci/test.sh e2e` | the Playwright browser tests against `BASE_URL` (the running container), or, without it, against a server started in the test process; keeps screenshots, videos and traces of failed tests | `E2E` |
| `ci/test.sh smoke` | the container smoke tests and the black-box journeys against `SMOKE_IMAGE` | `Container` |
| `ci/test.sh published` | the checks of the published image `PUBLISHED_IMAGE`, pulled without credentials | `Verify image` |

The version is computed by `scripts/image_metadata.py`, which plays the role of the lab's `ci/version.sh` and has its own unit tests ([versioning.md](versioning.md)). Every test level writes a JUnit report to `test-reports/<level>.xml`.

Run the pipeline's checks locally, in this order (the integration tests need the test database):

```bash
ci/build.sh
ci/test.sh unit
docker compose --profile test up -d --wait test-db
ci/test.sh integration
ci/coverage.sh
ci/build.sh image
SMOKE_IMAGE=hospital-devops:local ci/test.sh smoke
ci/container.sh start     # prints BASE_URL; PORT=8011 if 8000 is taken by the development stack
BASE_URL=http://127.0.0.1:8000 ci/test.sh e2e   # needs Chromium: python -m playwright install chromium
ci/container.sh stop
```

Without `BASE_URL`, `ci/test.sh e2e` starts the application in the test process instead, which needs no image.

Extra options are passed to pytest, for example `ci/test.sh unit -k image_metadata -q`.

## 2. Local checks before automating

Before the workflow was changed, every command was checked on a development computer (Lab 10, Task 0.1) on 2026-12-10: Windows 11 with WSL 2 (Ubuntu), Python 3.13, Docker 28.5.1 with Compose 2.40.2, branch of #309 based on `main` at `283fe19`.

| Check | Command | Result |
| --- | --- | --- |
| Build | `ci/build.sh` | passed in 9 s: no broken requirements, every module compiles, the application imports. A file with a syntax error and an import of a missing module each made it fail |
| Unit tests | `ci/test.sh unit` | 274 passed, 1 skipped (the deliberate failure of manual runs), 1032 deselected, in 18 s |
| Integration tests | `ci/test.sh integration`, with the `test-db` service | 971 passed, 336 deselected, in 11 min 54 s (on the Windows file system mounted in WSL; slower than on a CI runner) |
| Coverage gate | `ci/coverage.sh` | 100.0 % of 1610 statements and 280 branches. With the unit data alone it fails: 61.5 % is less than fail-under=100.0 |
| Docker image builds | `VERSION=0.4.0-local ci/build.sh image` | built as `hospital-devops:local`, with the labels `org.opencontainers.image.version=0.4.0-local` and `org.opencontainers.image.revision` (the commit) |
| The container answers on its health endpoint | `IMAGE=hospital-devops VERSION=local PORT=8001 docker compose -p lab10-check --env-file <synthetic .env> -f deploy/compose.yml up -d --wait`, then `curl localhost:8001/health` | `200` `{"status":"ok","database":"ok"}`. Without a database the same image answers `503` `{"status":"error","database":"unavailable"}`, because the health check includes the database |
| End-to-end tests against the running container | `SMOKE_IMAGE=hospital-devops:local ci/test.sh smoke` | 10 passed in 55 s: the smoke tests and the black-box journeys, which use only the HTTP interface of the container started from the image |
| Browser end-to-end tests | `ci/test.sh e2e` | 43 passed, 1 skipped (the deliberate failure), in 1 min 27 s. These still start the application inside the test process; #310 runs them against the container |

## 3. Design

The table is the specification of the pipeline (Lab 10, Task 0.3). "PR" is a pull request to `main`, "main" a push to `main` (a merged pull request), "tags" a pushed tag `v*`.

| Stage / job | Runs on | Needs | Produces | What a failure means |
| --- | --- | --- | --- | --- |
| `Version` | every event | — | outputs `version`, `channel`, `tags`, `commit_tag`, `image`: `X.Y.Z-dev.N` on `main`, `X.Y.Z-ci.N` with no image names on a pull request | the commit or the run number is invalid (a tag is handled by the release workflow) |
| `Lint` | PR, main | — | — | the code breaks a Ruff rule or is not formatted |
| `Build` | PR, main | `Version` | the installed and byte-compiled application (each later job builds again from the pip cache) | a dependency cannot be installed or conflicts, a module does not compile, or the application does not import |
| `Unit tests` | PR, main | `Build` | `test-results-unit`: JUnit report and coverage data | a rule of the code is broken |
| `Integration tests` | PR, main | `Build` | `test-results-integration`: JUnit report and coverage data | the routes, pages, models and the database do not work together |
| `Coverage` | PR, main | `Unit tests`, `Integration tests` | `coverage-report` and the coverage table in the run summary | a line or a branch of `app/` is not run by any test |
| `Container` | PR, main | `Version` | the image `hospital-devops:ci`, built once and labelled with the version and the commit, as the `tested-image` artifact (1 day) | the image does not build, or the running container fails its smoke tests or journeys |
| `E2E` | PR, main | `Container` | `test-results-e2e`; on failure `playwright-results` (14 days) and the container log in the job log | a user journey fails in a browser against the container of the image |
| `Publish` | main | every job above | `sha-<commit>`, `X.Y.Z-dev.N` and `dev` in GHCR, one digest | the registry refused the push, or the names do not share the tested digest |
| `Verify image` | main | `Publish` | — | the published image cannot be pulled without credentials or does not work |
| `Deploy (ephemeral)` | main; a manual run with `deploy_version` | `Coverage`, `Publish`, `Verify image` | `deployment-logs` | the published version does not deploy or start, or the blue-green switch lost requests |
| release: `Version` | tags | — | the version and the rc or release names | the tag is not `vX.Y.Z` or `vX.Y.Z-rc.N` |
| release: `Promote` | tags | `Version` | the rc or release names on the tested image; a release waits for the approval of `production` | the tagged commit has no tested image |
| release: `GitHub Release` | tags | `Version`, `Promote` | the GitHub Release with generated notes | the release could not be created |

`Unit tests` and `Integration tests` run in parallel, since neither needs the other, and the coverage gate runs once both have finished, because neither level alone covers `app/`. `Lint` and `Version → Container → E2E` do not depend on the build and test stages and run beside them, so a pull request still gets every result in one run. The image is built once per commit: `E2E` loads the image that `Container` built into the runner's Docker and tests its container, and on `main` `Publish` pushes that same image after every check passed. A pull request builds and tests the image but never pushes it. A failure stops only the jobs that need the failed one: when a unit test fails, `Integration tests` still runs and `Coverage` is skipped.

## 4. Required checks

The ruleset of `main` requires `Lint`, `Version`, `Build`, `Unit tests`, `Integration tests`, `Coverage`, `E2E` and `Container`, with the branch up to date. Every pull-request job is required because a skipped job does not block a merge: "A job that is skipped will report its status as "Success". It will not prevent a pull request from merging, even if it is a required check" ([GitHub Docs, using conditions to control job execution](https://docs.github.com/en/actions/writing-workflows/choosing-when-your-workflow-runs/using-conditions-to-control-job-execution), accessed 2026-12-10). If only the test jobs were required, a failed `Version` or `Build` would leave the required checks skipped and nothing required failing. With every job required, the failed job itself blocks the merge.

## 5. Evidence (Lab 10, Task 1)

- **Green run:** run [48431520194](https://github.com/ceciliagalvaoo/hospital-devops/actions/runs/48431520194) of pull request #329, on 2026-12-10.
  - Every pull-request job passed. `Version` gave `version=0.4.0-ci.230`, `channel=ci` and no image names, and `Coverage` reported 100.0 % of 1610 statements and 280 branches.
  - `Publish`, `Verify image` and `Deploy (ephemeral)` were skipped, because they run only on `main`.
  - Job graph: [task1-graph-green.png](lab10-evidence/task1-graph-green.png).
- **Red run:** run [48434143076](https://github.com/ceciliagalvaoo/hospital-devops/actions/runs/48434143076) of the throw-away pull request #330, which changes the expected version of one unit test. It was closed without merging.
  - `Unit tests` failed. `Integration tests`, `E2E` and `Container` still ran and passed, because they do not need `Unit tests`.
  - `Coverage`, `Publish`, `Verify image` and `Deploy (ephemeral)` were skipped.
  - The pull request was `BLOCKED` by the failed required check.
  - Job graph: [task1-graph-red.png](lab10-evidence/task1-graph-red.png); jobs of both attempts: [task1-red-run-jobs.txt](lab10-evidence/task1-red-run-jobs.txt).
- **`gh run view --log-failed`** printed only the log of the failed job, from which the cause is read without opening the run: `AssertionError: assert '0.3.0-dev.57' == '0.3.0-dev.58'` in `tests/test_image_metadata.py:28` ([task1-log-failed.txt](lab10-evidence/task1-log-failed.txt)).
- **`gh run rerun --failed`** started attempt 2 with only `Unit tests` running again; the other jobs kept the results of attempt 1. The test was still broken, so the run failed again: a rerun helps with a flaky failure, not with a real one.

## 6. Evidence (Lab 10, Task 2)

- **The end-to-end tests against the container, locally**, on 2026-12-10:
  - `ci/build.sh image`, then `PORT=8011 ci/container.sh start` (the development stack held port 8000), then `BASE_URL=http://127.0.0.1:8011 ci/test.sh e2e`: 43 passed, 1 skipped, in 1 min 55 s, with 418 requests in the container log;
  - without `BASE_URL`, the same tests still start the application in the test process;
  - an unreachable `BASE_URL` fails with "The application at BASE_URL=… is not healthy".
- **A port already in use is refused.** The first local run started the container while the development stack answered on port 8000. The container could not bind the port and stopped, and the tests reached the other application. `ci/container.sh` now refuses a port that already answers, and stops waiting when the container stops.
- **The image is pushed only from `main`, after the tests.** Run [48507573095](https://github.com/ceciliagalvaoo/hospital-devops/actions/runs/48507573095), the merge of #329:
  - `Publish` started at 08:55:32 UTC, after the last check (`Coverage`, 08:55:09–08:55:28);
  - it pushed `sha-107ce63`, `0.4.0-dev.233` and `dev`.
- **The labels of the pushed image**, read back with `docker image inspect` after an anonymous pull: [task2-image-labels.txt](lab10-evidence/task2-image-labels.txt).
