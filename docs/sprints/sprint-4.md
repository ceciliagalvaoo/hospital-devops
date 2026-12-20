# Sprint 4 — Completion and operational verification

| | |
| --- | --- |
| Dates | 2026-12-13 to 2026-12-26 (two weeks) |
| Goal | Complete the administrative workflows and the export, and verify performance, recovery and monitoring |
| Planned stories | US-11, US-16, US-17, US-18, US-25, US-26 (29 points) |
| Planning | Held and recorded on 2026-12-13 (#191) |
| Review and retrospective | 2026-12-26 (#192) |
| Release | `v1.0.0` (#192) |

This file is the record of the sprint ceremonies required by [planning.md](../planning.md) §1.3: the planning, the work log that replaces the Daily Scrum, and the review and retrospective. The pull request of each task adds its own work-log entry.

## 1. Sprint Planning

### 1.1 Goal and selected stories

The goal and the stories come from the projected sprint backlog in [planning.md](../planning.md) §2.6. They are all the required work left: with them, the 102 points of the baseline are complete.

| Story | Issue | Deliverable | Points | Priority |
| --- | --- | --- | --- | --- |
| US-11 | #87 | Update appointments while keeping the booking rules | 5 | P2 |
| US-16 | #66 | Deactivate doctors without deleting their historical appointments | 3 | P2 |
| US-17 | #47 | Deactivate patients without deleting their historical appointments or medical records | 3 | P2 |
| US-18 | #120 | Export authorised clinical data to CSV | 5 | P2 |
| US-25 | #150 | Verify the response-time and container-recovery requirements | 5 | P2 |
| US-26 | #156 | Display application and container metrics on a dashboard | 8 | P2 |
| **Total** | | | **29** | |

**Refinement** ([planning.md](../planning.md) §1.4 and [estimation.md](../estimation.md) §6): every story has acceptance criteria in [backlog.md](../backlog.md) §3, and their dependencies are done: booking (US-04) and the medical records (US-07, US-08) in Sprint 3, the container foundation (US-22) in Sprint 1. The doctors, patients and staff accounts already have an `is_active` field, and booking already refuses an inactive doctor or patient, so US-11, US-16 and US-17 build on existing rules. US-26 is the only 8-point story and was examined: its five tasks (#157–#161) separate the application metrics, the collectors, the dashboard, the automated checks and the manual check, and each fits a working session, so it is kept whole. No story is larger than 8 points. All selected stories and their 28 tasks are assigned to Sprint 4 in the GitHub Project.

### 1.2 Capacity

The measured velocities are **26, 23 and 24 points** (`docs/sprints/sprint-3.md` §4.1), **24.3 on average**. The 29 planned points are **5 points above** that average.

The improvement action of the Sprint 3 retrospective was to select the scope within the measured 24 points. **The Product Owner decided on 2026-12-13 to keep all 29 points instead**, for two reasons:

- this is the last sprint, and the six stories are the remaining required work: a story left out would not be delivered by the project;
- the platform stories US-25 and US-26, 13 of the 29 points, are never deferred ([planning.md](../planning.md) §2.1).

The decision is a known risk, not a forecast that the velocity has grown. It is managed in three ways:

1. **Order by risk** (§1.4): the stories that are never deferred and the least familiar work, US-26 and US-25, come first; the deferrable stories US-11 and US-18 come last.
2. **Midpoint check** on 2026-12-20 (§1.4), against a target written in advance.
3. **Fallback:** if the midpoint check shows the plan cannot be finished, the deferral order of [planning.md](../planning.md) §2.1 applies, US-18 and then US-11, decided with the Product Owner on that day and recorded in the work log. A deferred story returns to the backlog with its estimate, and the reduction of the required scope is discussed with the instructor and recorded in the review.

The other half of the retrospective action is kept: the review demonstration script is prepared by the midpoint check (§1.6).

### 1.3 Work without story points

| Item | Issue | Why it is in this sprint |
| --- | --- | --- |
| SPRINT4-01 — Planning and work log | #191 | Ceremony (this record) |
| SPRINT4-02 — Review, retrospective and release `v1.0.0` | #192 | Ceremony |

### 1.4 Task sequence

Dependencies were checked against [tasks.md](../tasks.md). Tasks are worked one at a time through the full cycle, and each task is refined when it starts.

1. #191 — this planning (closes on 2026-12-13).
2. Monitoring: US-26 (#157 → #158 → #159 → #160 → #161). The least familiar work and never deferred, so it comes first, as [planning.md](../planning.md) §2.6 allows; the dashboard then shows the load test of US-25.
3. Performance and recovery: US-25 (#151 → #152 → #153 → #154 → #155).
4. Deactivation: US-16 (#67 → #68 → #69 → #70 → #71), then US-17 (#48 → #49 → #50 → #51 → #52). Both reuse the same pattern, and they come before US-11, whose rules refuse an inactive doctor or patient.
5. Rescheduling: US-11 (#88 → #89 → #90 → #91).
6. Export: US-18 (#121 → #122 → #123 → #124), the first story of the deferral order.
7. #192 — review, retrospective and release `v1.0.0` on 2026-12-26.

**Midpoint check** (Sprint 2 retrospective action, kept in Sprint 3): on 2026-12-20 the work log records the points done and whether the review demonstration script is ready. The target is US-26, US-25 and US-16 (16 points). With less than half of the forecast (15 points) done, the fallback of §1.2 is decided with the Product Owner on that day.

At the planning, the first item of the sequence, #157 (T-26.1), was moved to *Ready* ([github-project.md](../github-project.md) §4).

### 1.5 Decisions

Decisions on the findings of the Sprint 3 Review (`docs/sprints/sprint-3.md` §4.3):

| Finding | Decision | Where |
| --- | --- | --- |
| Rescheduling without cancelling and booking again | Delivered by US-11 in this sprint | #87 |
| Filters of the agenda by date and doctor | US-19 stays optional (P3), first in the order of the optional stories below | #97 |
| A calendar view of the appointments | New extra story US-28 (3 points, P3, E4) with four tasks, in the backlog without a sprint, outside the 102-point baseline | #338 (#339–#342) |
| A correction added to a clinical record, keeping the original | New extra story US-29 (3 points, P3, E5) with four tasks, in the backlog without a sprint, outside the 102-point baseline: an addendum linked to the record, which itself stays unchanged (decision of 2026-12-09, #109) | #343 (#344–#347) |

US-28 and US-29 are recorded in [backlog.md](../backlog.md), [tasks.md](../tasks.md), [estimation.md](../estimation.md), [planning.md](../planning.md) §2.7 and [github-project.md](../github-project.md). The optional backlog is now 14 points, and the backlog 116 points in total.

Other decisions:

- **Optional stories:** none is selected; with 29 required points they are not expected to fit. If all six stories are done before the review, they are taken in this order: US-19 and US-28, asked for in the Sprint 3 review, then US-29, US-27, US-20 and US-21.
- **Review evidence** ([planning.md](../planning.md) §2.6): demonstrate rescheduling, deactivation with retained history, the scoped CSV export, the performance results, the automatic recovery and a refreshing metrics dashboard. The final review also checks the documentation, the activity diagram and the traceability between requirements, issues, branches, pull requests, tests and published images.
- **Demonstration script:** prepared by the midpoint check on 2026-12-20 (§1.6) and recorded in the work log that day, as the Sprint 3 retrospective asked. It is completed during the last week with the stories done after that date.
- **Release:** `v1.0.0` on the merge commit of the review (#192) if the review considers the application stable for its intended use; otherwise `v0.5.0`, with the reason recorded ([development/branching-strategy.md](../development/branching-strategy.md) §4).
- **Lab 10:** the lifecycle table of the Lab 10 report ([cicd-lab.md](../cicd-lab.md), Task 6.1) now records step 4, the release `v0.4.0` of 2026-12-12.

### 1.6 Demonstration script

Prepared for the midpoint check of 2026-12-20 (§1.4), from the review evidence of [planning.md](../planning.md) §2.6, and completed in the last week with the stories done after that date. About 30 minutes, on the developer's computer, with the Docker Compose stack at the merge commit of the review, and a classmate who has seen the previous sprints.

**Before the review:** start the stack with the monitoring profile (`docker compose --profile monitoring up -d --build`), seed the development accounts (`python -m app.seed`) and the demo dataset (`python -m app.demo_data`) as in [running-locally.md](../development/running-locally.md), and open Grafana at <http://127.0.0.1:3000> in a second window. Keep [performance.md](../performance.md) open for the recorded results.

1. **Rescheduling (US-11).** As a receptionist, open *Appointments* and choose *Change* on a scheduled appointment: move it to a free slot of another doctor and show "Appointment changed" with the row highlighted. Then try a slot held by another appointment, a time outside the doctor's availability and a past date: each is refused with its reason and nothing changes. Save the appointment with only a new reason: it does not conflict with itself. Log in as a doctor and show that the list has no *Change* and that `/appointments/<id>/edit` gives "Access denied".
2. **Deactivating a doctor (US-16).** As an administrator, deactivate a doctor who has appointments ahead: the confirmation counts them. Show the "Inactive" marks in the doctors list, the profile and the appointment list, the appointments still scheduled, the booking form without the doctor, and the doctor still logging in to complete a booked consultation.
3. **Deactivating a patient (US-17).** As a receptionist, find a patient with a history and deactivate the record: the search still finds it marked "Inactive", the appointments stay, the treating doctor still opens the record and the whole medical history, and the booking form no longer offers the patient.
4. **Exporting authorised data to CSV (US-18).** To be completed when US-18 is done: a doctor downloads only their own patients' data, and other roles are refused.
5. **Performance (US-25).** Show the load test results of [performance.md](../performance.md) (20 users for 60 seconds in CI, no failed requests, the 95th percentile against the target) and, if time allows, run `python scripts/loadtest.py` against the stack for 60 seconds while the dashboard is open.
6. **Automatic recovery (US-25).** Stop the application process with a crash, as in [performance.md](../performance.md), and show the container restarting on its own within seconds, the restart count increasing, and the session and data still there.
7. **Monitoring (US-26).** On the Grafana dashboard *Hospital — application and containers*, show the requests, error rate and latency of the load from step 5 and the container restart of step 6, refreshing every 30 seconds.
8. **Traceability and documentation.** Follow one story from the backlog to its issue, task issues, branches, pull requests with their checks, the tests that map its criteria (for example [us-11-automated-tests.md](../testing/us-11-automated-tests.md)), and the image published to GHCR and deployed to `test`. Show the activity diagram of an appointment ([diagrams](../diagrams/activity-appointment.png)) and the documentation index.
9. **Interview.** Ask for feedback on each story, problems noticed and missing features, and record it in §4.

## 2. Work log

Each entry records the completed work, the next action and any blockers.

### 2026-12-13

- **Done:**
  - Sprint 4 planning (§1): the six stories of [planning.md](../planning.md) §2.6 selected (29 points), above the average velocity of 24.3 by the Product Owner's decision, with the work ordered by risk, a midpoint check on 2026-12-20 and a fallback; the demonstration script due by the midpoint check.
  - Extra stories US-28 (#338, tasks #339–#342) and US-29 (#343, tasks #344–#347) created in the backlog from the Sprint 3 Review findings; [backlog.md](../backlog.md), [tasks.md](../tasks.md), [estimation.md](../estimation.md), [planning.md](../planning.md) §2.7 and [github-project.md](../github-project.md) updated.
  - Step 4 of the lifecycle table and the release of Task 4 in [cicd-lab.md](../cicd-lab.md) filled with the release `v0.4.0` (run 48963710263).
  - #157 moved to *Ready*.
- **Next:** US-26 from #157 T-26.1, the request, error and response-time metrics.
- **Blockers:** none.

### 2026-12-16

- **Done:**
  - Lab 11 organised: Tasks 0 to 5 run in the separate private repository `runner-demo`, so that no self-hosted runner serves this public repository; this repository records them in #349 (LAB11-01) and runs its deployments on a self-hosted runner in #350 (LAB11-02). Both issues are in Sprint 4, without story points.
  - #157 T-26.1, the request metrics of US-26 (`app/metrics.py`, `prometheus-client` 0.27.0):
    - every request is counted by method, route and status code, and timed in a histogram with a 2-second bucket (NFR-01);
    - the route label is the route's template, such as `/api/patients/{patient_id}`, so no identifier becomes a label; unknown paths are `unmatched`, the static files `/static` and unknown methods `other`;
    - an unhandled exception is counted with status 500;
    - the metrics are served on port 9100 (`METRICS_PORT`, set in the image), which is not published, and the application's port has no `/metrics`.
  - Checked in the container: three `/health` and one `/api/patients/42` were counted as `/health` 200 and `/api/patients/{patient_id}` 401, read on port 9100 from the container network, and port 9100 was not reachable from the host. Six mutations of `app/metrics.py` each made the new tests fail.
  - #158 T-26.2, Prometheus `v3.17.0` and cAdvisor `v0.61.1` in the Compose profile `monitoring` ([monitoring.md](../monitoring.md)): Prometheus scrapes the application's metrics port and cAdvisor every 15 seconds and is published on `127.0.0.1:9090` only; cAdvisor reads the host read-only, keeps only the Compose labels of the containers and is not published. The current cAdvisor image is on `ghcr.io/google/cadvisor`, not on `gcr.io`, where the pull of `v0.61.1` failed. Checked with the stack running: the three targets up, the requests by route template and status, the 95th percentile and the CPU and memory of each service returned by Prometheus. Five mutations of the configuration each made a contract test fail.
  - #159 T-26.3, Grafana `13.4.0` in the profile `monitoring`, with its Prometheus data source and the dashboard *Hospital — application and containers* provisioned from read-only files ([monitoring.md](../monitoring.md) §3): requests per second, the 5xx error rate, the 95th percentile, the share under 2 seconds, the request rate and the 4xx and 5xx rates, the response-time percentiles, and the CPU and memory of each service, refreshing every 30 seconds. Visitors may only view it; the administrator uses `GRAFANA_ADMIN_PASSWORD`. Two problems found while checking it: without any 5xx response the error panels showed *No data* instead of 0% (fixed with `or vector(0)`), and Grafana downloaded plugins at every start (switched off). Every panel query returned data with generated traffic, and the 5xx panels rose with the database stopped. Seven mutations of the configuration each made a contract test fail.
  - Between about 20:15 and 21:19 UTC, every Docker Hub pull of the GitHub-hosted runners was refused (`401 incorrect username or password`), although the project never logs in to Docker Hub: the checks of #353 and the deployment of the merge of #158 to `test` failed before running anything. No incident was declared by GitHub or Docker; reruns every ten minutes passed at 21:19, and nothing was changed.
  - #160 T-26.4, the checks of the running monitoring stack (`tests/smoke/test_monitoring.py`, 8 tests, in the `Container` job): with the profile `monitoring` started on free ports, requests to `/health`, to a refused `/api/patients/{id}` and to an unknown path are counted by Prometheus under their route templates and statuses within 45 seconds; the three targets are up; the CPU and memory of the stack's `app` and `db` are collected; the synthetic identifier and name sent in paths appear in no label; and Grafana serves the provisioned dashboard and reads the request metrics from Prometheus. `tests/compose_stack.py` now starts Compose profiles.
  - Defect #355 (T-26.6), found while preparing the manual check of #161: the developer's `.env`, created before #159, had no `GRAFANA_ADMIN_PASSWORD`, and with it empty Grafana accepted `admin`/`admin` as administrator (`GET /api/admin/settings`: HTTP 200). Fixed in Grafana's entry point, which now refuses to start with an empty or `admin` password; a required variable (`${GRAFANA_ADMIN_PASSWORD:?}`) was tried first, but Compose then refused the development stack without the profile too. The manual check of #161 waits for the fix.
  - #161 T-26.5, the manual check of the dashboard on `main` at `fe7d067`, in Chrome on Windows 11: 20 of 20 checks passed ([us-26-manual-checks.md](../testing/us-26-manual-checks.md)). The dashboard opened without a login and refreshed every 30 seconds; units and labels were readable, with routes as templates and no patient data; generated traffic, refused accesses and a stopped database each showed on the panels within a refresh. A database stopped for less than one collection interval left no gap in its line, so the check was repeated with a longer stop. No defect was found. US-26 is complete.
  - #349 LAB11-01, the report of Lab 11, Tasks 0 to 5 ([runner-lab.md](../runner-lab.md)): the runner experiments were made in the private repository `runner-demo`, because a self-hosted runner must not serve this public repository. A native runner and a Docker runner were installed, compared and operated; six problem scenarios were reproduced and fixed; six findings differ from the lab text, among them that only the service reads `.path`, and that a Compose restart keeps the "ephemeral" container's state. Every runner registration and the access token were removed at the end. The evidence and the runner files are copied into `docs/lab11-evidence/`, because `runner-demo` is private.
- **Next:** #350 LAB11-02, deployments of this project on a self-hosted runner.
- **Blockers:** none.

### 2026-12-17

- **Done:**
  - #350 LAB11-02, first part: the runner `hospital-deploy` installed as a service on the developer's machine, with only its own label, and `DEPLOY_RUNNER` set to it ([self-hosted-runner.md](../self-hosted-runner.md)). The workflows of every external fork pull request now need approval, because the repository is public.
  - The runner revealed that `deploy.yml` assumed a runner that is thrown away: the second deployment to `test` failed with `password authentication failed`, and nothing was rolled back, because the checkout had cleaned the deployment record. Fixed: a self-hosted runner keeps the database password and the records, and the blue-green rehearsal starts from nothing every time. After the fix, two deployments in a row passed, the unhealthy drill rolled back to the previous version, the blue-green switch lost 0 of 149 requests, and `0.4.0` was deployed to `production` from its tag after approval.
  - `runner-maintenance.yml`, a weekly clean-up of the runner that removes only this project's unused images and old runner logs, because the machine is shared.
  - #350, second part: the merge of #359 deployed `main` (`sha-3e90f45`) to `test` on the runner, with 0 of 140 requests lost in the blue-green switch, and the maintenance workflow removed only the three unused images of this project. Then `DEPLOY_RUNNER` was set back to `ubuntu-latest`, and the runner, its service and the environments on the machine were removed; the stricter approval of fork pull requests stays. Lab 11 is complete.
  - #151 T-25.1, the demo dataset and the load-test scenarios of US-25 ([running-locally.md](../development/running-locally.md)). `python -m app.demo_data` loads a synthetic clinic in about 6 seconds: 20 staff accounts, one per concurrent user of NFR-01, 15 doctors, 600 patients, 7,200 appointments over twelve weeks and 4,415 consultation records; it is reproducible and loads only once. `scripts/loadtest.py` signs in a virtual user per demo account and repeats the pages of each role, reading ids from the links, and reports the share of page requests within two seconds and the percentiles by route template. A first run on the developer's machine, 20 users for 60 seconds: 1,084 page requests, none failed, all within two seconds, 95th percentile 535 ms; the slowest page was the full appointment list of receptionists (up to 1.6 seconds), which lists all 7,200 appointments. Seven mutations each made a test fail.
  - #152 T-25.2, the load test of NFR-01 (`tests/smoke/test_performance.py`, in the `Container` job): an isolated stack from the image that is published, the demo dataset, and 20 users for 60 seconds. On the developer's machine: 1,068 page requests, none failed, all within two seconds, 95th percentile 548 ms; the receptionists' appointment list remains the slowest page (95th percentile 1.0 second). With that page made 2.1 seconds slower, the share fell below 95 % and the test failed; with `/staff` answering 500, the test of failed requests failed.
  - #153 T-25.3, the restart policy of NFR-02: `restart: unless-stopped` on the application, its database and the blue-green router in the three Compose files, and a readiness check of `/health` every 2 seconds on the application of `docker-compose.yml`, as in the deployment files. Checked on a running stack: three crashes, each a `SIGKILL` to the application process, were each restarted by Docker within a second and healthy again after about 6.6 seconds, and `/health` answered 200; a `docker compose stop` was respected. `docker kill` turned out to count as a deliberate stop, which Docker does not restart, so the crash is simulated by killing the process itself. `on-failure` was rejected because it ignores an exit with code 0, and Grafana keeps no policy so that its refusal to start (#355) does not loop.
  - #154 T-25.4, the crash and recovery test of NFR-02 (`tests/smoke/test_recovery.py`, in the `Container` job). A receptionist signs in and registers a synthetic patient, then the application process is ended four times: three `SIGKILL` crashes, sent from outside the container, and one clean exit with code 0. Each time the same container was restarted by Docker and healthy again within 30 seconds, and the receptionist, still signed in, found the patient. On the developer's machine: 6.2, 6.1 and 6.2 seconds after the crashes and 7.7 seconds after the clean exit. Mutations: with `restart: on-failure` the crashes recovered but the exit with code 0 did not, which confirms the choice of #153; without a policy nothing recovered; with every restart 35 seconds slower all four failed. A first version also checked the policy in the configuration, which made the first mutation fail for the wrong reason; that check was removed, as the contract tests of #153 already cover it.
  - #155 T-25.5, the results of US-25 in [performance.md](../performance.md): what is measured, the commands to run the checks again, the two environments, the results of two CI runs and of a run on the developer's machine, and the limitations. Both tests were run again on `main` with the documented command (7 passed): 1,080 page requests, all within two seconds, 95th percentile 588 ms; recoveries in 5.8, 5.7 and 5.9 seconds after the crashes and 7.3 after the clean exit. The summaries are kept in `docs/performance-evidence/`. The main limitation found: the appointment list shows every appointment without pages, so it is the slowest page (up to 1.85 seconds on the developer's machine) and grows with the data.
- US-25 closed (#150): both acceptance criteria verified by the tests of the `Container` job; image `sha-5bfdf9a` (`0.5.0-dev.281`) published, verified and deployed to `test` (run 50074115256).
- US-16, deactivate a doctor:
  - #67 T-16.1, doctor deactivation: `POST /api/doctors/<id>/deactivate`, for administrators. Only the status changes: the profile, the availability, every appointment and record, and the doctor's staff account are kept. Booking already refused inactive doctors and the booking form already listed only active ones (US-04), so new bookings stop at once. Two decisions: scheduled appointments are not cancelled, because they belong to patients and cancelling them is the reception's decision (US-12), and the staff account stays active, so the doctor can still complete them; deactivating the account is US-15. Four mutations (status unchanged, account also deactivated, appointments cancelled, receptionists allowed) each made a test fail.
  - #68 T-16.2, the confirmation page and the inactive indicator. `/doctors/<id>/deactivate` explains what is refused and what is kept, and counts the doctor's scheduled appointments from today, which stay booked, with a link to the appointments to move them. The profile and the list link to it while the doctor is active. An inactive doctor is marked "Inactive" in the profile, the doctors list and, for the reception, the appointment list, by a word with an outline, never by colour alone. Five mutations each made a test fail. The first run of two of them passed: the filter `-k deactivat` left out the counting tests, whose names do not contain the word; on the whole file both failed. The E2E tests of the doctor edit and registration then failed: Playwright matches link names by substring, so "Dr Synthetic Edit" also found the new "Deactivate Dr Synthetic Edit" link; the two E2E tests that open a doctor from the list (doctor edit and doctor registration) now ask for the exact name, and the accessible label stays.
  - #69 T-16.3, the deactivation and access tests (`tests/integration/test_us16_doctor_deactivation.py`, 24 tests, each deactivation through the API and the confirmation page), mapped to the acceptance criteria in [us-16-automated-tests.md](../testing/us-16-automated-tests.md). Only the status changes: the name, specialisation, account and availability are compared before and after, and the doctor can still sign in; an edit keeps an inactive doctor inactive. Receptionists and doctors receive HTTP 403, also for their own profile and the confirmation page; without a session, or after the administrator's own account is deactivated, HTTP 401. Eight mutations each made a test fail.
  - #70 T-16.4, the history retained and the bookings refused (`tests/integration/test_us16_history_and_bookings.py`, 24 tests, with the hospital clock fixed). The doctor's appointments and record are compared before and after a deactivation through the API and the page: nothing is cancelled or deleted. The reception, the inactive doctor (who still records a consultation booked for today) and another doctor still use the history, and the reception can still cancel the scheduled appointments. A booking is accepted while the doctor is active and the same request refused afterwards (HTTP 422, "Choose an active doctor."), through the API and the form, for receptionists and administrators; the form no longer offers the doctor. Five mutations each made a test fail. Both acceptance criteria of US-16 are now mapped in [us-16-automated-tests.md](../testing/us-16-automated-tests.md).
  - #71 T-16.5, the browser end-to-end test of US-16 (`tests/e2e/test_deactivate_doctor.py`): an administrator opens the confirmation of a doctor with a scheduled appointment, cancels once, then deactivates; the profile and the list show "Inactive" with the availability kept, the appointment stays scheduled, and in a second browser the reception sees it with the doctor marked inactive while the booking form no longer offers the doctor. Receptionists and doctors have no Doctors link and get "Access denied" at the confirmation. The first run failed in the test: alone in the test database, the doctor was the only one, so after the deactivation the form showed "no active doctor" instead of the availability list it tried to open; the test now checks that the doctor's availability is absent without opening the list. Five mutations each made it fail.
- US-16 closed (#66): both acceptance criteria verified by the tests of #69–#71. Image `sha-0bf939a` (`0.5.0-dev.291`) published, verified and deployed to `test` (run 50113094315). With US-26, US-25 and US-16, 16 points are done, the target of the midpoint check of 2026-12-20; the 11 pull requests planned for this week were merged by 2026-12-17, so US-17 starts ahead of plan.
- US-17, deactivate a patient:
  - #48 T-17.1, patient deactivation: `POST /api/patients/<id>/deactivate`, for receptionists and administrators. Only the status changes, as for doctors (#67): the record, its contacts, every appointment and the medical records are kept, and booking already refused inactive patients (US-04). Five mutations (status unchanged, contacts cleared, appointments cancelled, doctors allowed, receptionists refused) each made a test fail; two of them first ran unchanged, because Ruff had wrapped the function's signature and the text to replace no longer matched, and were run again on the formatted code.
  - #49 T-17.2, the confirmation page and the inactive indicator for patients, as for doctors (#68). `/patients/<id>/deactivate` explains what is refused and kept and counts the patient's scheduled appointments from today; the count of #68 now serves both, by doctor or by patient. An inactive patient is marked "Inactive" in the record, the search results, every appointment list and the doctor's view of the record, so the treating doctor sees it too. Two older tests found the result rows by a bare `<tr>` and missed the inactive row, which now has a class; they now accept any row. Six mutations each made a test fail.
  - #50 T-17.3, the deactivation and access tests (`tests/integration/test_us17_patient_deactivation.py`, 25 tests, each deactivation through the API and the confirmation page, by a receptionist and an administrator), mapped in [us-17-automated-tests.md](../testing/us-17-automated-tests.md). The record number, name, date of birth and contacts are compared before and after; the record is still opened and found, and a contact edit keeps it inactive. Doctors receive HTTP 403, also the treating doctor who may open the record; without a session, or once the receptionist's account is deactivated, HTTP 401. Eight mutations each made a test fail; after #48, each mutation is now reported as not applied when its text does not match.
  - #51 T-17.4, the history retained and the bookings refused (`tests/integration/test_us17_history_and_bookings.py`, 22 tests, with the hospital clock fixed). The patient's five appointments and two records, by two doctors, are compared before and after a deactivation through the API and the page: nothing is cancelled or deleted. Both treating doctors still read the record and the whole history, one still records the consultation booked for today, and the reception still lists and can cancel the appointments. A booking is accepted while the patient is active and the same request refused afterwards (HTTP 422, "Choose an active patient."), through the API and the form, for receptionists and administrators; the form no longer offers the patient. Six mutations each made a test fail. Both acceptance criteria of US-17 are now mapped.
  - #52 T-17.5, the browser end-to-end test of US-17 (`tests/e2e/test_deactivate_patient.py`): a receptionist registers a patient, who then has a scheduled appointment, finds the record by its number, cancels the confirmation once, then deactivates; the record shows "Inactive" with its number kept, the search still finds it, the appointment stays scheduled with the patient marked inactive, the booking form no longer offers the patient, and in a second browser the treating doctor still opens the record, marked inactive. Doctors have no Patients link and get "Access denied" at the confirmation. Six mutations each made it fail; all 48 E2E tests pass together.
  - US-17 closed (#47): both acceptance criteria verified by #48–#52. Image `sha-50f000a` (`0.5.0-dev.302`) published to GHCR, verified and deployed to `test` (run 50157245556). 21 of the 29 points are done.
  - #88 T-11.1, updating an appointment (US-11): `POST /api/appointments/<id>` for receptionists and administrators changes the doctor, date, start time and reason of a scheduled appointment, with the rules of a booking and its own patient. A slot left unchanged is not checked again, so the appointment never conflicts with itself and its reason can be corrected after the doctor's availability changed (the US-13 rule: availability changes apply to new and moved slots). The row is locked like a consultation does, and the partial unique index refuses a slot taken at the same moment; completed and cancelled appointments get HTTP 409. `tests/integration/test_appointment_update.py`, 27 tests. A first version also set the appointment apart in the conflict query; two mutations of it survived, because its own row can match the new slot only when the slot is unchanged, which is not checked, so the code was dead and I removed it. A rollback after an invalid change, releasing the lock, was not observable either: a test now checks that the transaction ends.
  - #89 T-11.2, the appointment-edit form: `/appointments/<id>/edit`, linked as "Change" from each scheduled appointment of the list, for receptionists and administrators. It shows the patient, who cannot be changed, and the slot as booked, and offers the doctor, date, start time and reason filled in as they are, with the doctors' availability; saving returns to the list with "Appointment changed: …" and the row highlighted. An invalid change shows the form again with each message and what was typed; an inactive patient or doctor is explained, completed and cancelled appointments explain why they cannot be changed (HTTP 409), doctors get "Access denied". `tests/integration/test_appointment_edit_pages.py`, 16 tests; ten mutations each made a test fail. §9 of architecture.md no longer lists rescheduling and the deactivations as not implemented.
- **Next:** #90 T-11.3, the update rules and access tests.
- **Blockers:** none.

### 2026-12-20

- **Done:**
  - Midpoint check (§1.4, the improvement action of the Sprint 2 and Sprint 3 retrospectives): US-26 (8), US-25 (5), US-16 (3) and US-17 (5) are done, 21 of the 29 forecast points, above the target of 16 points, so the fallback of §1.2 is not needed. Remaining: US-11 (5), with #88 and #89 merged, and US-18 (3), 6 tasks and the review. The demonstration script is ready (§1.6), with the export step to be completed when US-18 is done.
  - Lab 12 (automated UI tests with Playwright) added three tasks without story points (§1.3), like the labs of earlier sprints: #378 (the plan and structure of the browser tests), #379 (network control, API data and a second browser) and #380 (the report). Tasks 0 to 4 of the lab are made in a separate repository, `playwright-demo`.
  - #90 T-11.3, the acceptance and access tests of US-11 (`tests/integration/test_us11_appointment_update.py`, 55 cases, each change through the API and the edit form, by a receptionist and an administrator), mapped in [us-11-automated-tests.md](../testing/us-11-automated-tests.md). Mutations of the unchanged-slot rule, the inactive checks, the status check and the doctors' access each made tests fail. Removing only the conflict check of the rules left every test passing: the partial unique index then refuses the slot and the update reports it with the same message, so the final guard works on its own; removing it together with the translation of the index error made six tests fail. [testing.md](../testing.md) §2 now names the tests of US-11, US-16 and US-17 instead of their planned tasks.
  - #91 T-11.4, the browser end-to-end test of US-11 (`tests/e2e/test_reschedule_appointment.py`): a receptionist books two patients, opens the edit form of the first from the list, filled in as booked; the slot of the second is refused with its reason, the focus on the start time and what was typed kept; the move to a free slot is confirmed with the row highlighted, and the reason is corrected without moving the appointment. The doctor of the appointment sees no "Change" and gets "Access denied" at the form. Six mutations each made it fail; without the conflict check of the rules it still passes, because the database refuses the slot with the same message (#90).
  - US-11 closed (#87): all four acceptance criteria verified by #88–#91. Image `sha-ee101ec` (`0.5.0-dev.310`) published to GHCR, verified and deployed to `test` (run 50656854312). 26 of the 29 points are done; US-18 remains.
  - #378 LAB12-02, the plan and structure of the browser tests (Lab 12, Task 5): [ui-tests.md](../ui-tests.md) plans the tests of US-04, US-11 and US-17. The suite now logs in once per role and reuses the saved browser state (`saved_logins`, `signed_in`), page objects hold the locators and actions of the login page, the appointment list and the appointment forms, and the marker `ui_smoke` selects ten cases of the main journeys. The 50 tests took 115 s before and 84 s after. The first run with saved logins failed twice, both lessons of the lab: the page opened from a saved state starts blank, while the tests had relied on the login leaving them on the home page; and one test logged out of the saved administrator session, which ends it on the server, so every later administrator test was logged out. That test logs in through the form again, and the reason is documented.
  - #379 LAB12-03, network control, API data and a second browser (Lab 12, Task 5): `tests/e2e/test_network_and_api.py` checks with `page.route` and `page.expect_request` what the edit form sends (never the patient), that a save answered two seconds late is sent once, and that booking works when the stylesheet fails to load, and creates a patient and an appointment through the JSON API with `page.request` before changing it in the browser. The `E2E` job now also runs the `ui_smoke` subset in Firefox, and `ci/test.sh` writes an HTML report (pytest-html 4.2.0) and a JUnit report per browser, uploaded on every run. The whole suite passed in Firefox locally; WebKit needs system libraries installed with administrator rights, so it is not run. Bug found: with appointments in the list, `/appointments` was 657 px wide on a 320 px screen, because the hidden link texts escaped the scrolling region; the small-screen test had only visited empty lists. Fixed with one CSS rule and a regression test that fails without it; reported in [ui-tests.md](../ui-tests.md) §5. A dead end: a double submission of the booking form behind a slow response could not be reproduced reliably with route interception (Chromium destroys the page context on navigation, and the intercepted response changed the result in Firefox), so it is not claimed as a bug.
- **Next:** US-18 (#121–#124), the CSV export.
- **Blockers:** none.

## 3. Increment

To be completed by the review task (#192).

## 4. Sprint Review

To be completed by the review task (#192).

## 5. Sprint Retrospective

To be completed by the review task (#192).
