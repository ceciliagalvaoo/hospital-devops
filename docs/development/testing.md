# Testing and code quality

The test plan, with the tests of every user story, the pipeline and the thresholds, is in [testing.md](../testing.md); this page explains how to run the tests.

**Test** the application:

```bash
pytest
```

`pytest` runs the unit, endpoint and integration tests. Integration tests use an isolated PostgreSQL test database, separate from the development database. Start it before running the tests:

```bash
docker compose --profile test up -d --wait test-db
pytest
docker compose --profile test stop test-db
```

The `test-db` service runs only with the `test` profile, uses fixed synthetic credentials, listens on `127.0.0.1:5433` (`TEST_DB_PORT` in `.env`) and keeps its data in memory. Tests connect through `TEST_DATABASE_URL`, which defaults to that service. The fixtures in `tests/conftest.py` refuse a database whose name does not contain `test`, apply all migrations at the start of the session and roll them back at the end, and run each test in a transaction that is rolled back afterwards. Use the `db_session` fixture for database access in tests. When the test database is not running, integration tests are skipped locally with instructions; in CI (`CI=true`) they fail instead.

**Lint and format** the code with Ruff, configured in `ruff.toml`:

```bash
ruff check .            # lint
ruff format .           # format the code
ruff format --check .   # check formatting without changing files
```

**Measure coverage** of the application code, which is also the **coverage gate**:

```bash
pytest --cov=app --cov-report=term-missing
```

`.coveragerc` measures lines **and branches** of `app/` and fails the run below **100 %** ("FAIL Required test coverage of 100.0% not reached"), so the rule is the same locally and in the `Coverage` job of CI, which combines the coverage of the `Unit tests` and `Integration tests` jobs (`ci/coverage.sh`). The same commands as CI run locally with the scripts of `ci/` ([pipeline.md](../pipeline.md) §1). Run it on the whole suite with the test database started: a single test file or skipped integration tests cover less and fail the gate. Code that cannot run inside the test process is excluded explicitly with `# pragma: no cover` and justified in its pull request; today the only exclusion is the command-line entry point of `app/seed.py`.

Why 100 %: the application is small (404 statements, 82 branches) and is already fully covered, so any lower threshold would let new untested code in without anyone noticing, while keeping 100 % costs little at this size. Branches are included because a condition whose other outcome is never tested is untested logic even when every line ran. Coverage is necessary, not sufficient: it shows what was executed, not what was checked, so each task also asserts the behaviour and uses mutation checks. The threshold is reviewed in each sprint retrospective (Lab 7, Task 6, #216).

**Test records** are kept in [docs/testing/](../testing): test maps of which automated tests verify each acceptance criterion of a story, and dated manual checklists. US-01: [automated tests](../testing/us-01-automated-tests.md), [manual checks](../testing/us-01-manual-checks.md). US-02: [automated tests](../testing/us-02-automated-tests.md), [manual checks](../testing/us-02-manual-checks.md). US-03: [automated tests](../testing/us-03-automated-tests.md), [manual checks](../testing/us-03-manual-checks.md). US-04: [automated tests](../testing/us-04-automated-tests.md), [manual checks](../testing/us-04-manual-checks.md). US-05: [automated tests](../testing/us-05-automated-tests.md). US-06: [automated tests](../testing/us-06-automated-tests.md). US-07: [automated tests](../testing/us-07-automated-tests.md), [manual checks](../testing/us-07-manual-checks.md). US-08: [automated tests](../testing/us-08-automated-tests.md). US-12: [automated tests](../testing/us-12-automated-tests.md). US-09: [automated tests](../testing/us-09-automated-tests.md). US-10: [automated tests](../testing/us-10-automated-tests.md). US-13: [automated tests](../testing/us-13-automated-tests.md). US-14: [automated tests](../testing/us-14-automated-tests.md). US-15: [automated tests](../testing/us-15-automated-tests.md). US-11: [automated tests](../testing/us-11-automated-tests.md). US-16: [automated tests](../testing/us-16-automated-tests.md). US-17: [automated tests](../testing/us-17-automated-tests.md). US-18: [automated tests](../testing/us-18-automated-tests.md). US-23: [manual checks of blocked merges](../testing/us-23-manual-checks.md). US-24: [manual checks of the image publication](../testing/us-24-manual-checks.md).

The published-image checks are marked `published` and excluded by default. They pull an image from the registry instead of building it, start it with PostgreSQL and the migration step through Docker Compose, and check that it reports a working database on `/health`, serves the login page, does not run as root and carries the labels of this repository. `EXPECTED_REVISION` and `EXPECTED_VERSION` additionally compare the commit and version labels:

```bash
PUBLISHED_IMAGE=ghcr.io/ceciliagalvaoo/hospital-devops:sha-<commit> \
EXPECTED_REVISION=<full commit SHA> \
pytest -m published
```

The container smoke tests are marked `smoke` and excluded by default. They require Docker with Docker Compose:

```bash
pytest -m smoke
```

The black-box journeys in `tests/smoke/test_black_box_journey.py` are part of the smoke run: after seeding the development accounts, they use only HTTP against the running container, without application code, to log in as each role, open every area (HTTP 200 for the role's areas, 403 for the others), log out (HTTP 401 afterwards), and register and find a patient as the front desk while a doctor is refused. In CI they run against the image that is published (`SMOKE_IMAGE`).

Each smoke run starts an isolated Compose project with settings based on `.env.example` and a free host port. It checks that PostgreSQL becomes healthy, migrations are applied to the latest revision before the application starts, `/health` reports the database status (HTTP 200, and HTTP 503 with the database stopped), the application does not run as root and the application does not start when the migration step fails. The project, its volume and its images are removed afterwards; a local `.env` is not used.

The monitoring checks in `tests/smoke/test_monitoring.py` (US-26, #160) start a second isolated stack with the Compose profile `monitoring`, on free ports for the application, Prometheus and Grafana. They send requests to the application and wait, at most two scrapes and a margin (45 s), until Prometheus counts them: `/health` with 200, a refused `/api/patients/{id}` with 401 and an unknown path with 404, each under its route template. They check that the three Prometheus targets are up, that the CPU and memory of the stack's `app` and `db` are collected, that no label of the request metrics contains the synthetic identifier or name sent in the paths, and that Grafana serves the provisioned dashboard to a visitor and reads the request metrics from Prometheus. They take about three minutes, most of it the start of Grafana.

The load test in `tests/smoke/test_performance.py` (US-25, #152) checks NFR-01. It starts a third isolated stack from the same image, loads the synthetic demo dataset (`python -m app.demo_data`) and runs the scenarios of `scripts/loadtest.py` for 60 seconds (`LOAD_TEST_SECONDS` changes it): 20 users, each signed in with its own demo account, use the pages of their role with a pause of about one second between pages. It fails when fewer than 95 % of the page requests finished within two seconds, when any page request failed, or when the load was not real (fewer than 20 users, too few requests, or a role's pages missing). It prints the report by page and writes the summary and every timed request to `test-reports/load.json`. It takes about a minute and a half.

The crash and recovery test in `tests/smoke/test_recovery.py` (US-25, #154) checks NFR-02 on another isolated stack. A receptionist signs in and registers a synthetic patient; then the application process is ended four times: three crashes, each a `SIGKILL` to the process sent from outside the container (as the out-of-memory killer would), and one clean exit with code 0 (`SIGTERM`). Each time the test checks that the application stopped answering, then that Docker restarted the same container and that it is healthy and answers `/health` with 200 within 30 seconds, and that the receptionist, still signed in, finds the patient: the data and the session survived. `docker kill` is not used, because Docker treats it as a deliberate stop and does not restart the container. The recovery times are printed and written to `test-reports/recovery.json`. It takes about a minute. The results of both tests and their limitations are in [performance.md](../performance.md).

The browser end-to-end tests are marked `e2e` and excluded by default as well. They use Playwright for Python with a headless Chromium and need the test database; install the browser once, then run them:

```bash
python -m playwright install chromium   # once; on a fresh Linux machine add --with-deps
pytest -m e2e
pytest -m e2e --headed --slowmo 500     # watch the browser
```

A pytest fixture starts the application with Uvicorn on a free local port against the test database, unless `BASE_URL` points at an application that is already running: CI tests the container of the image built for the commit that way, and so can a computer (`ci/container.sh`, [pipeline.md](../pipeline.md) §1). The fixtures also create one synthetic account per role (`e2e.receptionist`, `e2e.doctor`, `e2e.administrator`), which are deleted afterwards. For each role, the tests log in through the login page, check that the navigation shows exactly the areas of the role and that each opens, check that the other areas return "Access denied" with HTTP 403, log out and check that a protected page then shows the login page with HTTP 401. A further test registers a patient through the navigation and the form as a receptionist and as an administrator, checks the error summary and the focus, the saved record with its confirmation and that a reload does not register the patient twice (US-03); another registers two patients, searches by name and by record number, opens the correct record and checks the empty state (US-09); another edits the contact details from the record, with an invalid e-mail first, and reloads the record (US-10); another registers a doctor, first with invalid data, and views the profile and the list (US-02), with a doctor account created for the test and deleted afterwards with its profile; another edits a doctor's details and availability, first with an overlapping range, and reloads the profile and the form (US-13); another deactivates a receptionist who stays logged in in a second browser and checks that its session and a new login are refused (US-15); two doctors log in one after the other and each sees only their own appointments, and a direct request for another doctor's appointment is refused (US-05); another books an appointment from the navigation and sees a conflicting booking of the same slot refused (US-04); another creates a staff account, first with passwords that do not match, logs out and logs in with the new account and its role (US-14); their patients have unique synthetic names and are deleted afterwards. Further tests open every page at a width of 320 px, also with the longest allowed login, and fail if a page scrolls horizontally. When end-to-end and integration tests are selected together, the end-to-end tests run last, because their accounts stay in the database for the whole run.

Most tests do not log in through the form: `saved_logins` logs in once per role at the start of the run and saves the browser state to pytest's temporary directory, and `signed_in(role)` opens a page from it. Tests of the login, of logging out and of accounts made for the test log in through the form. Page objects for the login page, the appointment list and the appointment forms are in `tests/e2e/pages.py`. `pytest -m "e2e and ui_smoke"` runs the most important journeys only, and `--browser firefox` runs them in Firefox, as CI does after the whole suite in Chromium. `ci/test.sh e2e` writes an HTML and a JUnit report per browser to `test-reports/`. `tests/e2e/test_network_and_api.py` controls the network with `page.route` and prepares data through the API with `page.request`. The plan and structure are described in [ui-tests.md](../ui-tests.md).

To inspect a failed end-to-end test, download `playwright-results` from the run's summary page and open the trace of the failed test, which replays each step with the page, network and console:

```bash
python -m playwright show-trace trace.zip
```

The trace can also be opened at <https://trace.playwright.dev> without installing anything; the file stays in the browser.
