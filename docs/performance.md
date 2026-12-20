# Performance and recovery

How the two non-functional requirements of US-25 (#150) are verified, how to run the checks again, the results and what they do not show.

| Requirement | Text ([requirements.md](requirements.md)) | Verified by |
| --- | --- | --- |
| NFR-01 — Performance | At least 95% of page requests must complete within two seconds with 20 concurrent users against the seeded demo dataset. | `tests/smoke/test_performance.py` (#152), with the demo dataset and the scenarios of #151 |
| NFR-02 — Recovery | After an application process crashes, the container must restart automatically within 30 seconds using a declared restart policy. | the restart policy (#153) and `tests/smoke/test_recovery.py` (#154) |

Both tests are smoke tests: they run in the `Container` job of every CI run, against the image that is then published, and fail the pipeline when a requirement is not met.

## 1. What is measured

### Performance (NFR-01)

- **Data:** the demo dataset of `app/demo_data.py`. It has 20 staff accounts (4 receptionists, 15 doctors, 1 administrator), 600 patients, about 7,200 appointments over twelve weeks and about 4,400 consultation records. Every name, contact and clinical text is invented. The same day gives the same rows. See [running-locally.md](development/running-locally.md).
- **Users:** 20 virtual users, one per demo account, each signed in through the login form with its CSRF token and its own session. They run for 60 seconds.
- **What each user does:** it opens the pages of its role, with a pause of 0.5 to 1.5 seconds (one second on average) between pages:
  - a receptionist opens the home page, searches for a surname, opens a patient, the appointments and the booking form;
  - a doctor opens the home page, the appointments, the record and the medical history of one of their patients;
  - the administrator opens the home page, the doctors, a doctor's profile and the staff accounts.
- **Ids:** they are read from the links of the pages, as a person would follow them.
- **What counts:** each page request, timed from sending it to the last byte of the response.
  - A request that fails, with an HTTP error or a status other than 200, counts as *not* within two seconds and fails the test on its own.
  - The sign-in is timed apart, as it is not a page.
- **The test fails when:**
  - fewer than 95% of page requests finished within two seconds;
  - any page request failed;
  - the load was not real: fewer than 20 users made requests, there were too few requests, or one of the roles' pages never ran.
- **Results:** reported by route template (`/patients/{patient_id}`), never by id.

### Recovery (NFR-02)

- **The declared policy:** `restart: unless-stopped` on the application, its database and the blue-green router, in the three Compose files. The application also has a readiness check of `/health` every 2 seconds, and `/health` answers 200 only when the database is reachable. The reasons are in [architecture.md §8](architecture.md#8-design-decisions).
- **Setup:** the test starts a stack, signs a receptionist in and registers a synthetic patient.
- **What it does:** it ends the application process four times:
  - three crashes, each a `SIGKILL` to the process sent from the host's process namespace, as the out-of-memory killer would;
  - one clean exit with code 0, a `SIGTERM` to the process from inside the container.
- **What each run must show:**
  - the application stopped answering;
  - Docker restarted the same container (its restart count went up by one);
  - it is healthy and answers `/health` with 200 within 30 seconds of the end of the process;
  - the receptionist, still signed in, finds the patient. The data and the session, which are stored in the database, survived.
- **The time measured:** from sending the signal until the application is healthy and answers. This is longer than the restart itself.

## 2. How to run them again

- **Requirements:** Docker with Compose, and the development environment of [running-locally.md](development/running-locally.md), whose `requirements-dev.txt` includes `httpx2` and pytest.
- **The commands:** from the repository root, with the stack built from the working tree:

```bash
python -m pytest -m smoke tests/smoke/test_performance.py tests/smoke/test_recovery.py -v -s
```

To test an image that is already built, for example the one CI tests, set `SMOKE_IMAGE=<image>`. To change how long the load lasts, set `LOAD_TEST_SECONDS` (60 by default). `-s` prints the report by page and the recovery times.

- **What it creates:** each test starts its own Compose project, `hospital-smoke-<random>`, on a free port, and removes it at the end, also when it fails.
- **The results:** they go to `test-reports/load.json` (the summary and every timed request) and `test-reports/recovery.json`. In CI they are part of the `test-results-container` artifact of the run, kept for 14 days.

The load scenarios can also be run by hand against a stack that is already running, with the dataset loaded:

```bash
docker compose run --rm app python -m app.demo_data
python scripts/loadtest.py --base-url http://127.0.0.1:8000 --password "$SEED_PASSWORD" --users 20 --duration 60
```

## 3. Environments

| | Developer machine | CI |
| --- | --- | --- |
| Machine | laptop with a 13th Gen Intel Core i5-1335U; WSL 2 with 12 logical CPUs and 8 GB of memory | GitHub-hosted runner `ubuntu-latest`, image `ubuntu-26.04` version 20261214.36.1 ([GitHub-hosted runners](https://docs.github.com/en/actions/using-github-hosted-runners/using-github-hosted-runners/about-github-hosted-runners)) |
| Docker | Docker Engine 28.5.1 on Ubuntu 24.04 (WSL), Compose 2.40.2 | the runner's Docker Engine and Compose |
| Application | the image built from the working tree | the image of the run (`hospital-devops:ci`), the one that is published |
| Stack | `docker-compose.yml`: one application container (one Uvicorn process) and PostgreSQL 17, on the same machine as the load generator | the same |

## 4. Results

### Performance

| Run | Page requests | Failed | Within 2 s | p50 | p95 | Max | Evidence |
| --- | --- | --- | --- | --- | --- | --- | --- |
| CI, run 50057698763 (#362) | 1,126 | 0 | 100% | 34 ms | 445 ms | 1,253 ms | [load-ci-50057698763.json](evidence/performance/load-ci-50057698763.json) |
| CI, run 50069099478 (#364) | 1,181 | 0 | 100% | 10 ms | 252 ms | 614 ms | [load-ci-50069099478.json](evidence/performance/load-ci-50069099478.json) |
| Developer machine, 2026-12-17, `main` at 90cb31c | 1,080 | 0 | 100% | 53 ms | 588 ms | 1,850 ms | [load-local-2026-12-17.json](evidence/performance/load-local-2026-12-17.json) |

NFR-01 is met with a wide margin: every page request finished within two seconds in every run, against a requirement of 95%.

The slowest page is the receptionists' and administrators' appointment list, `/appointments`:

- on the developer machine, its 95th percentile was 1,083 ms and its slowest request 1,850 ms;
- in CI, its slowest request was 1,253 ms in run 50057698763.

All other pages had a 95th percentile under 0.9 seconds. The appointment list shows every appointment, about 7,200 rows, in one page.

### Recovery

| Run | Crash 1 | Crash 2 | Crash 3 | Exit with code 0 | Evidence |
| --- | --- | --- | --- | --- | --- |
| CI, run 50069099478 (#364) | 5.5 s | 5.5 s | 5.8 s | 6.9 s | [recovery-ci-50069099478.json](evidence/performance/recovery-ci-50069099478.json) |
| Developer machine, 2026-12-17, `main` at 90cb31c | 5.8 s | 5.7 s | 5.9 s | 7.3 s | [recovery-local-2026-12-17.json](evidence/performance/recovery-local-2026-12-17.json) |

NFR-02 is met: the application was healthy again in under 8 seconds every time, against a limit of 30.

- **Where the time goes:** Docker started the container again within a second. Most of the rest is the start of Python and the application, plus the first health check, which runs two seconds after the start.
- **The clean exit takes longer:** about a second more, because Uvicorn first shuts down gracefully.
- **The policy was checked against alternatives.** With `restart: on-failure`, the crashes recovered but the exit with code 0 did not. Without a policy, nothing recovered (#154).

## 5. Limitations

- **One machine, one process.** The load generator, the application and the database run on the same machine, which suits a check but is not production capacity planning. The application runs one Uvicorn process. The results show that the requirement holds in this configuration, not how much more load it takes.
- **Twenty users are the requirement, not the limit.** The demo dataset has exactly 20 staff accounts, one per concurrent user of NFR-01. The scenario refuses more, so no higher load was tried.
- **Pages, not browsers.** A page request is the HTML document. The style sheet and the script are static files and are not timed. Browser rendering is not measured either; the Playwright tests (E2E) cover the pages in a browser, but not their speed.
- **Think time.** Each user waits about a second between pages, so the 20 users together send about 18 requests a second. Without pauses the load would be higher than what 20 people can produce.
- **The appointment list grows with the data.** `/appointments` lists every appointment without pages. It is the slowest page, and on the developer machine its slowest request reached 1.85 seconds. The time grows with the number of appointments, so a clinic with much more data than the demo dataset could exceed two seconds on that page. Paging or a date filter would remove the risk; neither is in the current scope.
- **Results vary between runs.** In CI the 95th percentile was 445 ms in one run and 252 ms in another, because hosted runners are shared machines. The requirement is checked on every run, not once.
- **Which crashes are covered.** The tests cover a crash of the application process, by `SIGKILL`, and its exit, with code 0.
  - `docker kill` and `docker stop` are deliberate stops, and Docker does not restart the container after them.
  - Docker on its own does not restart a container that is only *unhealthy*: a process that hangs without exiting stays down until someone acts. The health check makes the state visible in `docker compose ps` and to the deployment scripts.
  - If the process crashes again within 10 seconds of each start, Docker waits longer before each new start (from 100 ms, doubling each time). The test's three crashes, each after the application was healthy, stayed under 6 seconds.
- **Deployed environments.** The tests run on isolated stacks of `docker-compose.yml`. The deployment files declare the same policy, which the contract tests of #153 check, but the crash was not repeated on the deployed `test` and `production` environments.
