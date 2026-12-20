# CI/CD pipeline

This page explains the pipeline of the Hospital Management System to a new team member (Lab 10, Task 7). It was built in steps: #309 (scripts and stages), #310 (end-to-end tests against the container), #311 (secrets and environments), #312 (the reusable deployment and the release bundle), #313 (drills and timing) and #314 (this documentation and the maintenance). The report of the lab, with the answers to its questions, is [Lab 10 report](labs/lab10-cicd/report.md).

Other pages hold the details, so this page links to them: [development/ci.md](development/ci.md) describes every job, [versioning.md](versioning.md) the versions and channels, [publishing.md](publishing.md) the registry, and [deployment.md](deployment.md) the deployment strategies and environments.

| Need | Section |
| --- | --- |
| the overview and the workflows | [Overview](#overview) |
| the jobs | §3 |
| the data flow | §10 |
| secrets, variables and environments | §7 |
| the deployment options and how to switch them | §8 |
| running the pipeline's commands locally | §1 |
| how to release | §11 |
| how to roll back | §12 |
| troubleshooting | §13 |
| maintenance: Dependabot, retention, the badge | §14 |

## Overview

```mermaid
flowchart LR
    subgraph ci["ci.yml: pull request and push to main"]
        V[Version] --> B[Build]
        B --> U[Unit tests]
        B --> I[Integration tests]
        U --> C[Coverage]
        I --> C
        V --> K[Container]
        K --> E[E2E]
        L[Lint]
        C --> P[Publish]
        E --> P
        L --> P
        P --> VI[Verify image]
        VI --> DT[Deploy to test]
    end
    subgraph rel["release.yml: tag vX.Y.Z-rc.N or vX.Y.Z"]
        RV[Version] --> PR[Promote]
        PR --> RD[Deploy]
        PR --> GR[GitHub Release with the bundle]
    end
    P -- "sha-commit, X.Y.Z-dev.N, dev" --> GHCR[(GHCR)]
    GHCR -- "the tested image of the tagged commit" --> PR
    DT -. "uses" .-> DY[deploy.yml]
    RD -. "uses" .-> DY
```

Everything above the line `Publish` runs on a pull request as well as on `main`, and nothing in a pull request needs a secret. A pull request builds and tests the image but never pushes it.

| Workflow | Trigger | Purpose |
| --- | --- | --- |
| `.github/workflows/ci.yml` | a pull request to `main`, a push to `main`, or by hand | builds and tests every change, and on `main` publishes the tested image and deploys it to `test` |
| `.github/workflows/release.yml` | a pushed tag `v*` | promotes the tested image of the tagged commit to an rc or a release (no rebuild), deploys it, and creates the GitHub Release with the deployment bundle |
| `.github/workflows/deploy.yml` | called by the two workflows above (`workflow_call`), or by hand (`workflow_dispatch`) | deploys one published version to one environment and verifies it (§8) |
| `.github/workflows/runner-maintenance.yml` | weekly, or by hand | cleans the self-hosted deployment runner, only while `DEPLOY_RUNNER` names one ([self-hosted-runner.md](self-hosted-runner.md) §5) |
| `.github/dependabot.yml` | weekly | opens a pull request when an action used by the workflows has a new version (§14) |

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
| `E2E` | PR, main | `Container` | `test-results-e2e`, with the HTML and JUnit reports per browser; on failure `playwright-results` (14 days) and the container log in the job log | a user journey fails in a browser against the container of the image: every test in Chromium, and the `ui_smoke` subset in Firefox (#379) |
| `Publish` | main | every job above | `sha-<commit>`, `X.Y.Z-dev.N` and `dev` in GHCR, one digest | the registry refused the push, or the names do not share the tested digest |
| `Verify image` | main | `Publish` | — | the published image cannot be pulled without credentials or does not work |
| `Deploy to test` (calls `deploy.yml`) | main | `Version`, `Verify image` | `deployment-logs-test`; the `test` deployment in the environment's history | the published version does not deploy or start, or the blue-green switch lost requests |
| release: `Version` | tags | — | the version and the rc or release names | the tag is not `vX.Y.Z` or `vX.Y.Z-rc.N` |
| release: `Promote` | tags | `Version` | the rc or release names on the tested image; a release waits for the approval of `production` | the tagged commit has no tested image |
| release: `Deploy` (calls `deploy.yml`) | tags | `Version`, `Promote` | a release candidate deployed to `test`, a release to `production` after the approval | the version does not deploy or start, or the environment has no `CSRF_SECRET` |
| release: `GitHub Release` | tags | `Version`, `Promote` | the GitHub Release with generated notes and the deployment bundle | the release could not be created |

`Unit tests` and `Integration tests` run in parallel, since neither needs the other, and the coverage gate runs once both have finished, because neither level alone covers `app/`. `Lint` and `Version → Container → E2E` do not depend on the build and test stages and run beside them, so a pull request still gets every result in one run. The image is built once per commit: `E2E` loads the image that `Container` built into the runner's Docker and tests its container, and on `main` `Publish` pushes that same image after every check passed. A pull request builds and tests the image but never pushes it. A failure stops only the jobs that need the failed one: when a unit test fails, `Integration tests` still runs and `Coverage` is skipped.

## 4. Required checks

The ruleset of `main` requires `Lint`, `Version`, `Build`, `Unit tests`, `Integration tests`, `Coverage`, `E2E` and `Container`, with the branch up to date. Every pull-request job is required because a skipped job does not block a merge: "A job that is skipped will report its status as "Success". It will not prevent a pull request from merging, even if it is a required check" ([GitHub Docs, using conditions to control job execution](https://docs.github.com/en/actions/writing-workflows/choosing-when-your-workflow-runs/using-conditions-to-control-job-execution), accessed 2026-12-10). If only the test jobs were required, a failed `Version` or `Build` would leave the required checks skipped and nothing required failing. With every job required, the failed job itself blocks the merge.

## 5. Evidence (Lab 10, Task 1)

- **Green run:** run [48431520194](https://github.com/ceciliagalvaoo/hospital-devops/actions/runs/48431520194) of pull request #329, on 2026-12-10.
  - Every pull-request job passed. `Version` gave `version=0.4.0-ci.230`, `channel=ci` and no image names, and `Coverage` reported 100.0 % of 1610 statements and 280 branches.
  - `Publish`, `Verify image` and `Deploy (ephemeral)` were skipped, because they run only on `main`.
  - Job graph: [task1-graph-green.png](labs/lab10-cicd/evidence/task1-graph-green.png).
- **Red run:** run [48434143076](https://github.com/ceciliagalvaoo/hospital-devops/actions/runs/48434143076) of the throw-away pull request #330, which changes the expected version of one unit test. It was closed without merging.
  - `Unit tests` failed. `Integration tests`, `E2E` and `Container` still ran and passed, because they do not need `Unit tests`.
  - `Coverage`, `Publish`, `Verify image` and `Deploy (ephemeral)` were skipped.
  - The pull request was `BLOCKED` by the failed required check.
  - Job graph: [task1-graph-red.png](labs/lab10-cicd/evidence/task1-graph-red.png); jobs of both attempts: [task1-red-run-jobs.txt](labs/lab10-cicd/evidence/task1-red-run-jobs.txt).
- **`gh run view --log-failed`** printed only the log of the failed job, from which the cause is read without opening the run: `AssertionError: assert '0.3.0-dev.57' == '0.3.0-dev.58'` in `tests/test_image_metadata.py:28` ([task1-log-failed.txt](labs/lab10-cicd/evidence/task1-log-failed.txt)).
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
- **The labels of the pushed image**, read back with `docker image inspect` after an anonymous pull: [task2-image-labels.txt](labs/lab10-cicd/evidence/task2-image-labels.txt).

## 7. Secrets, variables and environments

### Inventory

| Name | Kind | Scope | Used by | How to replace the value |
| --- | --- | --- | --- | --- |
| `GITHUB_TOKEN` | secret created by GitHub for every job | one job; its permissions come from `permissions:` (`contents: read` by default) | `Publish` (`packages: write`), the release workflow's `Promote` (`packages: write`) and `GitHub Release` (`contents: write`) | nothing to replace: a new token is issued for every job and expires when the job ends |
| `CSRF_SECRET` | environment secret | `test` and `production`, a different value in each | the deployment of that environment (#312), which gives it to the container when it starts, as the key that signs the CSRF tokens (`app/csrf.py`: at least 32 characters, shared by the blue and green instances) | `openssl rand -hex 32 \| gh secret set CSRF_SECRET --env <environment>`, then deploy the environment again. Forms opened before the new key is in use are refused once and must be reloaded |
| `DEPLOY_RUNNER` | repository variable | every workflow of the repository | the deployment jobs (#312), as `runs-on: ${{ vars.DEPLOY_RUNNER \|\| 'ubuntu-latest' }}`: not set or `ubuntu-latest` deploys on a GitHub-hosted runner, the label of a self-hosted runner deploys on that machine | `gh variable set DEPLOY_RUNNER --body <runner label>`; `gh variable delete DEPLOY_RUNNER` returns to GitHub-hosted runners |
| `POSTGRES_PASSWORD` of an ephemeral deployment | value created in the run | one run of `deploy.yml` on a GitHub-hosted runner | the database of that ephemeral environment | nothing to replace: created by `openssl rand` in each run, masked, and deleted with the environment |

No value is written in the repository or baked into the image: secrets reach the container as environment variables when it starts. No check of a pull request uses a secret or an environment. Secrets are not passed to workflows of pull requests from forks, and an environment can wait for an approval, so the contract test `test_no_check_depends_on_a_secret_or_an_environment` keeps every check free of both. The values were created by `openssl rand -hex 32` and sent straight to `gh secret set`, so they were never shown or stored on the computer.

### Environments and their protection rules

| Environment | Protection rules | Secrets | Used by |
| --- | --- | --- | --- |
| `test` | none: every deployment runs at once | `CSRF_SECRET` | `Publish` (records each pushed image as a deployment to `test`), the release workflow for a release candidate, and the deployments of #312 |
| `production` | required reviewer: `ceciliagalvaoo` (self-review allowed, because there is a single maintainer); deployment policy: only tags matching `v*`; administrators can bypass the rules | `CSRF_SECRET` | the release workflow for a release, and the deployment to production of #312 |

A job that declares `environment: production` pauses until the reviewer approves it in **Review deployments**, and is refused for any other ref than a `v*` tag.

### Demonstration

A throw-away workflow on the branch `lab10-secrets-demo` printed the secret and the variable in each environment. It was never merged, and the branch and its tag were deleted afterwards. Full log: [task3-secrets-demo.txt](labs/lab10-cicd/evidence/task3-secrets-demo.txt).

| | `test` (run [48516433411](https://github.com/ceciliagalvaoo/hospital-devops/actions/runs/48516433411), push of the branch) | `production` (run [48516474072](https://github.com/ceciliagalvaoo/hospital-devops/actions/runs/48516474072), push of the tag `v0.0.0-secrets-demo`) |
| --- | --- | --- |
| `CSRF_SECRET` printed directly | `***`: masked in the log | `***` |
| its length | 64 | 64 |
| first 12 hex digits of its SHA-256 | `9c3113d777cd` | `e176f68542be`: a different value |
| `DEPLOY_RUNNER` | `ubuntu-latest`, printed as it is (a variable is not masked) | `ubuntu-latest` |
| approval | none | the job waited from 09:37:38 to 09:38:11 UTC, until `ceciliagalvaoo` approved it |

The masking only replaces the exact value of a secret: a transformed value, such as its hash or its characters one by one, is printed unmasked. That is why the demonstration prints only a short prefix of a hash of a random value. The same tag also started the release workflow (run [48516474206](https://github.com/ceciliagalvaoo/hospital-devops/actions/runs/48516474206)). There `Version` refused it because `v0.0.0-secrets-demo` is not a version, and `Promote` and `GitHub Release` were skipped, so nothing was published. The deployment history of `production` keeps the demonstration's entry for the tag.

## 8. Deployment (Lab 10, Tasks 4 and 5)

`.github/workflows/deploy.yml` deploys one published version to one environment. It is called through `workflow_call`, and it can be run by hand (`workflow_dispatch`) for the drills.

| Input | Meaning |
| --- | --- |
| `environment` | `test` or `production`. The job declares it, so it receives that environment's `CSRF_SECRET` and its protection rules apply |
| `version` | the published name of the image: `sha-<commit>` from `main`, `X.Y.Z-rc.N` or `X.Y.Z` from a release |
| `image` | the image repository, `ghcr.io/ceciliagalvaoo/hospital-devops` by default |
| `bluegreen_from` | when set, a blue-green pair is also switched from this version to the new one while a probe sends requests (Lab 9); `ci.yml` passes `latest` |
| `drill` | `none`, or `unhealthy`: the version is deployed, then a copy of it that never becomes healthy, which must be rolled back |

The job runs as follows:

1. It fails at once when the environment has no `CSRF_SECRET`, naming the command that sets it.
2. It writes the settings of the environment, with a database password created in the run.
3. It deploys with `deploy/deploy-regular.sh`, which applies the migrations of the version, waits for the health check, runs the smoke test, and rolls back to the previously deployed version when the verification fails.
4. On a GitHub-hosted runner it removes the environment and its data afterwards, and the deployment logs are kept for 14 days.

| Caller | When | Environment | Version |
| --- | --- | --- | --- |
| `ci.yml`, `Deploy to test` | a push to `main`, after `Publish` and `Verify image` | `test` | `sha-<commit>`, the tested image |
| `release.yml`, `Deploy` | a tag `vX.Y.Z-rc.N`, after `Promote` | `test` | `X.Y.Z-rc.N` |
| `release.yml`, `Deploy` | a tag `vX.Y.Z`, after `Promote` | `production`: waits for the approval | `X.Y.Z` |
| by hand | the drills | any | any published name |

A release therefore asks for two approvals of `production`. The first, on `Promote`, allows the release names; the second allows the deployment.

**Where it deploys: Option A and Option D.**

- **Option A.** With `DEPLOY_RUNNER` unset or `ubuntu-latest`, the deployment runs on a GitHub-hosted runner, so every deployment is an ephemeral environment that proves the version deploys, migrates, starts and answers, and is then removed.
- **Option D.** Every GitHub Release carries the deployment bundle: `compose.yml`, `deploy-regular.sh`, `lib.sh` and `env.example`. A version is deployed on any machine with Docker from the downloaded files ([deploy/README.md](../deploy/README.md), "Deploying from a release").
- **Self-hosted runner.** To deploy on a machine of our own instead, register a self-hosted runner there and set `DEPLOY_RUNNER` to its label. The environment then stays running between deployments: the checkout keeps the deployment records and the database password (#350). Only the deployment jobs go there; every build and test job stays on GitHub-hosted runners. Lab 11 ran the lifecycle on the runner `hospital-deploy` ([self-hosted-runner.md](self-hosted-runner.md)).

**How to switch between the options.** The workflows do not change; only the repository variable `DEPLOY_RUNNER` does:

| Where the deployments of `deploy.yml` run | Command |
| --- | --- |
| a GitHub-hosted runner, an ephemeral environment (Option A, the current setting) | `gh variable set DEPLOY_RUNNER --body ubuntu-latest`, or `gh variable delete DEPLOY_RUNNER` |
| a self-hosted runner, for example a team server with the label `hospital-server` (Option B) | register the runner on that machine with the label, then `gh variable set DEPLOY_RUNNER --body hospital-server` |

Option D needs no switch: every GitHub Release carries the bundle, whichever runner the deployments use.

**Checked locally before the change**, on 2026-12-10, with the published image `sha-c6836f9`:

- `deploy/deploy-regular.sh sha-c6836f9 test` made it live on port 8101.
- In the `unhealthy` drill, a copy of it built from `deploy/broken.Dockerfile` never became healthy. The script rolled back ("sha-c6836f9 is live again"), exited with 1, and `/health` answered `{"status":"ok","database":"ok"}`.
- The bundle files, copied alone into another folder with their own `.env`, deployed it to `prod` on port 8100. `docker ps` showed the application and the database healthy, and `/health` answered 200.

The runs of the workflow itself, once it was on `main` (logs: [task4-deploy-drills.txt](labs/lab10-cicd/evidence/task4-deploy-drills.txt)):

| What | Run | Result |
| --- | --- | --- |
| a push to `main` deploys to `test` | [48524489544](https://github.com/ceciliagalvaoo/hospital-devops/actions/runs/48524489544) | `sha-e3b4f57` live, with 135 requests and 0 failed during the blue-green switch |
| drill: a missing secret | [48527313466](https://github.com/ceciliagalvaoo/hospital-devops/actions/runs/48527313466) | failed at its first check, nothing deployed (§9) |
| drill: a version that never becomes healthy | [48527331965](https://github.com/ceciliagalvaoo/hospital-devops/actions/runs/48527331965) | rolled back, `sha-e3b4f57` live again |
| the release candidate `v0.4.0-rc.1` on `61f76e3` | [48540945893](https://github.com/ceciliagalvaoo/hospital-devops/actions/runs/48540945893) | promoted with the digest of `sha-61f76e3`, deployed to `test`, and a [pre-release](https://github.com/ceciliagalvaoo/hospital-devops/releases/tag/v0.4.0-rc.1) with the four bundle files |
| `production`, from the tag | [48541192636](https://github.com/ceciliagalvaoo/hospital-devops/actions/runs/48541192636) | waited from 12:01 UTC for the required reviewer, approved, deployed at 12:06 UTC |

A deployment from the bundle alone: the four files of the pre-release were downloaded into an empty folder with `gh release download v0.4.0-rc.1`, and `.env` was made from `env.example` with random secrets. `ENV_FILE=.env ./deploy-regular.sh 0.4.0-rc.1 prod` made `0.4.0-rc.1` live on port 8100: `docker ps` showed the application and the database healthy, and `/health` answered 200.

The image keeps the label `org.opencontainers.image.version=0.4.0-dev.247`, the version it was built as, because promotion adds a name and never rebuilds.

## 9. Failure drills and timing (Lab 10, Task 6)

### Drills

Each drill broke the pipeline in one way. The drills on pull requests used the throw-away pull requests #330 and #335, closed without merging, and the drill tags were deleted. Logs: [task6-drills.txt](labs/lab10-cicd/evidence/task6-drills.txt), [task4-deploy-drills.txt](labs/lab10-cicd/evidence/task4-deploy-drills.txt) and [task1-red-run-jobs.txt](labs/lab10-cicd/evidence/task1-red-run-jobs.txt).

| Drill | Run | Failed job | Skipped jobs | Final state |
| --- | --- | --- | --- | --- |
| a failing unit test (#330) | [48434143076](https://github.com/ceciliagalvaoo/hospital-devops/actions/runs/48434143076) | `Unit tests` | `Coverage` and the jobs of `main` | merge blocked; `Integration tests`, `E2E` and `Container` still ran |
| a compile error (#335, push 1) | [48530540462](https://github.com/ceciliagalvaoo/hospital-devops/actions/runs/48530540462) | `Build`, `Lint` and `Container` (`SyntaxError` in `app/security.py`, line 23) | `Unit tests`, `Integration tests`, `Coverage`, `E2E` | merge blocked |
| a broken Dockerfile (#335, push 2) | [48531225639](https://github.com/ceciliagalvaoo/hospital-devops/actions/runs/48531225639) | `Container` (`RUN exit 1` failed the image build) | `E2E`, which needs the image | merge blocked; the build and test stages passed |
| a failing end-to-end test (#335, push 3) | [48533846219](https://github.com/ceciliagalvaoo/hospital-devops/actions/runs/48533846219) | `E2E`: 2 failed, 41 passed | the jobs of `main` | merge blocked. The container log printed by the job showed the application answering 403 as it should, so the test was wrong; the traces were kept in `playwright-results` |
| two pushes in a row (#335, pushes 4 and 5) | [48536202004](https://github.com/ceciliagalvaoo/hospital-devops/actions/runs/48536202004) and [48536227602](https://github.com/ceciliagalvaoo/hospital-devops/actions/runs/48536227602) | none | — | the first run was cancelled ("Canceling since a higher priority waiting request for ci-335 exists"), and the second passed |
| a tag on an untested commit (`v0.0.1-rc.1` on the last commit of #335) | [48536578875](https://github.com/ceciliagalvaoo/hospital-devops/actions/runs/48536578875) | `Promote`: "No tested image … sha-2f9f785 … Tag a commit of main that passed the CI workflow." | `Deploy`, `GitHub Release` | no release and no image name was created |
| a tag that is not a version (`v0.0.0-secrets-demo`, #311) | [48516474206](https://github.com/ceciliagalvaoo/hospital-devops/actions/runs/48516474206) | `Version`: "Images are published only from refs/heads/main or tags vMAJOR.MINOR.PATCH …" | `Promote`, `Deploy`, `GitHub Release` | nothing published |
| a missing secret (`deploy.yml` in an environment without `CSRF_SECRET`) | [48527313466](https://github.com/ceciliagalvaoo/hospital-devops/actions/runs/48527313466) | `Deploy to drill-no-secret`, at its first check, with the command that sets the secret | every deployment step | nothing deployed; the environment created by the drill was deleted |

The deployment drill of a version that never becomes healthy is in §8 and [task4-deploy-drills.txt](labs/lab10-cicd/evidence/task4-deploy-drills.txt): run [48527331965](https://github.com/ceciliagalvaoo/hospital-devops/actions/runs/48527331965) deployed `sha-e3b4f57`, then a copy of it that never became healthy. That copy was rolled back, and `/health` answered 200 on `sha-e3b4f57`.

The tools for a failed run were each used once:

- `gh run view <run> --log-failed` prints only the logs of the failed jobs, and was used on every red run.
- `gh run rerun <run> --failed` ran only the failed job again, as attempt 2 of run 48434143076.
- A debug re-run, `gh run rerun --job <job> --debug`, ran the `Build` job of run 48530540462 again with 356 `##[debug]` lines in its log.
- Annotations put the cause on the summary of the run and on the line of the file: Ruff's findings (`--output-format=github`) and the `::error::` messages of the workflows, such as the missing secret.

### Timing, one improvement, and the timing again

The duration of a run, from its start to its last job, read from the runs' timestamps:

| Run | Whole run | `Integration tests` | Longest path |
| --- | --- | --- | --- |
| before: pull request #333, run [48521948890](https://github.com/ceciliagalvaoo/hospital-devops/actions/runs/48521948890) | 11 min 36 s | 10 min 36 s | `Version → Build → Integration tests → Coverage` |
| before: `main` after #333, run [48524489544](https://github.com/ceciliagalvaoo/hospital-devops/actions/runs/48524489544), up to the deployment | 13 min 00 s | 9 min 46 s | the same, then `Publish → Verify image → Deploy to test` |
| after: pull request #334, run [48529605860](https://github.com/ceciliagalvaoo/hospital-devops/actions/runs/48529605860) | **3 min 29 s** | **1 min 28 s** | `Version → Container → E2E` |

**The cause.** The 971 integration tests took about 0.62 s each, with no slow outlier: the slowest took 1.7 s. bcrypt at the application's cost factor 12 took 365 ms to hash and 416 ms to check a password on a development computer, against 1.4 ms each at cost 4. Nearly every integration test creates an account and logs in, which is one hash and one check.

**The improvement.** `tests/conftest.py` makes the tests hash with cost 4, the lowest bcrypt accepts:

- the application and the image keep cost 12 (NFR-03 requires at least 10);
- the tests that check the stored cost, marked `real_password_cost`, use the application's cost, and so do the end-to-end tests, which test the application as it runs;
- a hash keeps its cost factor, so hashes of either cost are still checked correctly;
- if the marker is ignored, 7 tests fail.

The longest path of a pull request is now the image and its end-to-end tests. The drills on #335 still took about 11 minutes in their integration tests, because that branch started from `main` before this change.

## 10. Data flow

| What | From | To | How |
| --- | --- | --- | --- |
| `version`, `channel`, `tags`, `commit_tag`, `image` | `Version` | every later job | job outputs (`needs.version.outputs.*`), computed once per run by `scripts/image_metadata.py` |
| the Docker image `hospital-devops:ci` | `Container` | `E2E` and `Publish` | the artifact `tested-image` (`docker save`, kept 1 day), loaded with `docker load` |
| the coverage data | `Unit tests`, `Integration tests` | `Coverage` | the artifacts `test-results-unit` and `test-results-integration` (14 days) |
| `BASE_URL` of the running container | `ci/container.sh start` | `ci/test.sh e2e` in the same job | `$GITHUB_ENV` |
| test reports, coverage report, Playwright traces of failures, deployment logs | each job | people | artifacts of the run, 14 days (§14) |
| the tested image | `Publish` | `Verify image`, `Deploy to test`, the release workflow, people | GHCR: `sha-<commit>`, `X.Y.Z-dev.N`, `dev`; one digest |
| the rc and release names | `Promote` | `Deploy`, people | GHCR: `X.Y.Z-rc.N` (and `rc`), or `X.Y.Z`, `X.Y` and `latest`; the same digest as `sha-<commit>` |
| the deployment bundle | `GitHub Release` | operators | the assets of the GitHub Release: `compose.yml`, `deploy-regular.sh`, `lib.sh`, `env.example` |
| `CSRF_SECRET`, `DEPLOY_RUNNER` | the repository settings | `deploy.yml` | the environment's secret and the repository variable (§7) |

The final artifacts live in two places: the **registry** ([GHCR package](https://github.com/ceciliagalvaoo/hospital-devops/pkgs/container/hospital-devops)) holds every image, and the **releases page** holds the release notes and the deployment bundle of every rc and release.

## 11. How to release

Only the project owner tags and approves ([versioning.md](versioning.md) §5).

**Before tagging:**

1. The commit is on `main`, and its `CI` run passed up to `Deploy to test`: `gh run list --branch main --workflow CI --limit 3`.
2. Its image exists: `docker buildx imagetools inspect ghcr.io/ceciliagalvaoo/hospital-devops:sha-<commit>`.
3. The version follows [versioning.md](versioning.md): `vX.Y.Z-rc.N` for a candidate, `vX.Y.Z` for the release, with `X.Y.Z` the version of the current dev builds (`X.Y.Z-dev.N`).

**The release candidate, then the release:**

```bash
git switch main && git pull
git log --oneline -1                 # the commit whose CI run passed
git tag v0.4.0-rc.1 && git push origin v0.4.0-rc.1
gh run watch "$(gh run list --workflow Release --limit 1 --json databaseId --jq '.[0].databaseId')"
# check the rc in test, then tag the same commit:
git tag v0.4.0 && git push origin v0.4.0
```

A release waits twice for the approval of `production`, in **Actions → the run → Review deployments**: first `Promote`, then `Deploy`.

**After the release:**

1. Every name has the digest of `sha-<commit>`: the `Promote` job checks it, and its summary lists the names.
2. The GitHub Release exists, with the four bundle files: `gh release view v0.4.0`.
3. The deployment passed: the environment's page lists it, with the version and who approved it.
4. Record the release in the work log of the sprint.

A tag on a commit without a tested image, or a tag that is not a version, publishes nothing (§9). Delete such a tag: `git push origin :refs/tags/<tag>`. A release tag is never moved or deleted; a faulty release is replaced by a new version ([publishing.md](publishing.md) §7).

## 12. How to roll back

A rollback deploys the previous good version again. The migrations only run forward, so the previous version must still work with the current schema ([deployment.md](deployment.md) §4).

**An automatic rollback.** `deploy/deploy-regular.sh` deploys the previous version again by itself when the new one fails its health check or its smoke test. The `unhealthy` drill shows it (§9).

**`test`.** Deploy the previous version by hand. Its name is in the job summary of an earlier `CI` run on `main`, or in the environment's deployment history:

```bash
gh workflow run deploy.yml --ref main -f environment=test -f version=sha-<previous commit>
```

**`production`.** The environment only accepts `v*` tags, so start the run from the tag of the release that failed, and give the previous release as the version. The run waits for the approval like any production deployment:

```bash
gh workflow run deploy.yml --ref v0.4.1 -f environment=production -f version=0.4.0
```

Then withdraw the faulty release ([publishing.md](publishing.md) §7): mark it in its notes, and point `latest` and `X.Y` back to the previous release.

With Option A each run is an ephemeral environment, so these commands verify and record the earlier version; on a self-hosted runner (§8) they replace the running version.

**A machine deployed from the bundle (Option D):** `./deploy-regular.sh <previous version> prod` in the folder of the bundle. On the blue-green environment of Lab 9, `deploy/switch.sh <the other colour>` is the fastest rollback ([deployment.md](deployment.md) §6, with how to check that it worked).

## 13. Troubleshooting

Failures met while building and breaking the pipeline (§9):

| Symptom | Cause | Fix |
| --- | --- | --- |
| `Build`, `Lint` and `Container` red with `SyntaxError` or `invalid-syntax`; the test jobs skipped | the code does not compile | read the annotation on the line (Ruff) or `gh run view <run> --log-failed`; reproduce with `ci/build.sh` |
| only `Container` red, with `ERROR: failed to build`; `E2E` skipped | the Dockerfile is broken | reproduce with `ci/build.sh image`; the failing instruction is printed in the log |
| `E2E` red, the other jobs green | a user journey fails in the browser, or the test expects the wrong thing | the job prints the container log: when the application answered as it should (for example 403 for a refused role), the test is wrong. The traces of failed tests are in the artifact `playwright-results` (open with `python -m playwright show-trace`) |
| `Promote` red: "No tested image … Tag a commit of main that passed the CI workflow." | the tag is on a commit that never passed `CI` on `main` (for example a branch commit) | delete the tag (`git push origin :refs/tags/<tag>`) and tag a commit of `main` whose run passed |
| a deployment red at "Check the secret of the environment" | the environment has no `CSRF_SECRET`, or the environment name is wrong (a new name creates an empty environment) | `openssl rand -hex 32 \| gh secret set CSRF_SECRET --env <environment>`, then run the deployment again |
| a run marked cancelled with "Canceling since a higher priority waiting request … exists" | a newer push to the same pull request | nothing: the newer run checks the newer commit |
| locally, `ci/container.sh start` refuses to start | another application already answers on the port (for example the development stack on 8000) | `PORT=8011 ci/container.sh start` |
| integration tests very slow locally | the test database is not running, or each test hashed passwords at the full cost | `docker compose --profile test up -d --wait test-db`; the tests use bcrypt cost 4 (`tests/conftest.py`) |

A flaky failure can be re-run with `gh run rerun <run> --failed`, which runs only the failed jobs; a real failure fails again. `gh run rerun --job <job id> --debug` repeats a job with debug logs.

## 14. Keeping it healthy

- **Dependabot** (`.github/dependabot.yml`) checks the actions of the workflows every week and opens a pull request per update, with a `ci:` commit message. The pull request runs the required checks like any other, and none of them needs a secret, so an update is merged only when everything passes.
- **Artifact retention.** Every uploaded artifact has a `retention-days`:
  - 1 day for `tested-image`, which is only needed during its run;
  - 14 days for the test reports, the coverage report, the Playwright traces and the deployment logs.

  A contract test (`test_every_artifact_has_a_retention`) fails when an upload has none.
- **Dev images in the registry.** Dev versions (`sha-<commit>`, `X.Y.Z-dev.N`) older than 30 days and without an rc or release name may be deleted from the package page at the end of a sprint. Release and rc versions are never deleted ([publishing.md](publishing.md) §8).
- **The status badge** of `ci.yml` on `main` is at the top of [README.md](../README.md).
- **The required checks** of `main` are in §4.
- **The self-hosted deployment runner**, when one is used: `runner-maintenance.yml` removes the unused images of this project and old runner logs every week ([self-hosted-runner.md](self-hosted-runner.md) §5).
