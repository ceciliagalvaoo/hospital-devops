# Sprint 3 — Appointments and clinical workflow

| | |
| --- | --- |
| Dates | 2026-11-29 to 2026-12-12 (two weeks) |
| Goal | Deliver the appointment and consultation workflow with authorised access to medical history |
| Planned stories | US-04, US-05, US-06, US-07, US-08, US-12 (24 points) |
| Planning | Held and recorded on 2026-11-29 (#189) |
| Review and retrospective | 2026-12-12 (#190) |
| Release | `v0.4.0` (#190) |

This file is the record of the sprint ceremonies required by [planning.md](../planning.md) §1.3: the planning, the work log that replaces the Daily Scrum, and the review and retrospective. The pull request of each task adds its own work-log entry.

## 1. Sprint Planning

### 1.1 Goal and selected stories

The goal and the stories come from the projected sprint backlog in [planning.md](../planning.md) §2.5.

| Story | Issue | Deliverable | Points | Priority |
| --- | --- | --- | --- | --- |
| US-04 | #73 | Schedule appointments with availability and double-booking protection | 8 | P1 |
| US-05 | #82 | Show each doctor their own appointments | 2 | P1 |
| US-06 | #103 | Allow doctors to open assigned patients' records | 3 | P1 |
| US-07 | #108 | Record consultations and complete appointments | 5 | P1 |
| US-08 | #115 | Read authorised patients' medical histories | 3 | P1 |
| US-12 | #92 | Cancel appointments while preserving history and releasing slots | 3 | P2 |
| **Total** | | | **24** | |

**Refinement** ([planning.md](../planning.md) §1.4 and [estimation.md](../estimation.md) §6): every story has acceptance criteria in [backlog.md](../backlog.md) §3, and their dependencies on US-01, US-02 and US-03 are satisfied by Sprints 1 and 2. US-04 is the only 8-point story and was examined: its eight tasks (#74–#81) each fit a working session, and the booking rules, the transactional creation and the form are separate tasks, so it is kept whole. No story is larger than 8 points. All selected stories and their 30 tasks are assigned to Sprint 3 in the GitHub Project. The *Done when* conditions of each task are refined when the task starts, as in the previous sprints.

### 1.2 Capacity

The measured velocities are **26 points** in Sprint 1 and **23 points** in Sprint 2 (`docs/sprints/sprint-2.md` §4.1), 24.5 on average. The 24 planned points are within that range, so the projected scope of [planning.md](../planning.md) §2.5 is kept. The sprint also contains one small task without points from the Sprint 2 Review and the two ceremony tasks. If the capacity is not enough, US-12 and then US-08 are deferred first: US-12 is the only P2 story, and US-08 ends the clinical chain, so deferring it leaves no story half-done ([planning.md](../planning.md) §2.1).

### 1.3 Work without story points

| Item | Issue | Why it is in this sprint |
| --- | --- | --- |
| T-02.7 — Show the half-hour rule at the availability time fields | #280 | Feedback of the Sprint 2 Review (§1.5) |
| SPRINT3-01 — Planning and work log | #189 | Ceremony (this record) |
| SPRINT3-02 — Review, retrospective and release `v0.4.0` | #190 | Ceremony |

### 1.4 Task sequence

Dependencies were checked against [tasks.md](../tasks.md). Tasks are worked one at a time through the full cycle, and each task is refined when it starts. The order follows the implementation order of [planning.md](../planning.md) §2.5.

1. #189 — this planning (closes on 2026-11-29).
2. #280 — T-02.7, small and independent, before the booking form reuses the doctors' availability.
3. Booking: US-04 (#74 → #75 → #81 → #76 → #78 → #77 → #79 → #80). The validator's unit tests (#81) follow the validator, and the acceptance tests (#78) follow the transactional creation, before the form.
4. The doctor's view: US-05 (#83 → #84 → #85 → #86), then US-06 (#104 → #105 → #106 → #107).
5. Clinical records: US-07 (#109 → #110 → #111 → #112 → #113 → #114), then US-08 (#116 → #117 → #118 → #119).
6. Cancellation: US-12 (#93 → #94 → #95 → #96).
7. #190 — review, retrospective and release `v0.4.0` on 2026-12-12.

**Midpoint check** (Sprint 2 retrospective action, `docs/sprints/sprint-2.md` §5): on 2026-12-06 the work log records the points done. The target is US-04, US-05 and US-06 (13 points); with less than half of the forecast (12 points) done, the scope is re-planned with the Product Owner on that day.

At the planning, the unblocked items #280 (T-02.7) and #74 (T-04.1) were moved to *Ready* ([github-project.md](../github-project.md) §4).

### 1.5 Decisions

Decisions on the findings of the Sprint 2 Review (`docs/sprints/sprint-2.md` §4.3):

| Finding | Decision | Where |
| --- | --- | --- |
| The 30-minute rule of the availability is not visible enough before a time is entered | The rule is shown next to the start and end fields of each row, in the registration and edit forms | T-02.7 (#280) |
| The time fields show AM/PM | Kept: Chrome's native time field follows the browser and the operating system's language; the behaviour is documented in the same task | T-02.7 (#280) |
| No way to reactivate a deactivated account | New extra story US-27 (2 points, P3, E1) with four tasks, in the backlog without a sprint, outside the 102-point baseline; selected when capacity remains | #275 (#276–#279), [backlog.md](../backlog.md), [tasks.md](../tasks.md), [estimation.md](../estimation.md), [planning.md](../planning.md) §2.7 |
| No appointments yet | Appointments are the goal of this sprint | US-04 |
| US-13: the retention of existing appointments after a doctor update could not be tested | Tested with US-04: the acceptance tests of booking (T-04.5, #78) include a doctor update that keeps the doctor's existing appointments | #78 |

Other decisions:

- **Self-deactivation** (design choice of US-15, #20): an administrator cannot deactivate its own account, so at least one active administrator always remains. Confirmed by the Product Owner and kept.
- **Review evidence** ([planning.md](../planning.md) §2.5): demonstrate booking, refusal of conflicting bookings, doctor-specific access, consultation completion, medical history and cancellation, including negative authorisation tests and concurrent-booking verification.
- **Retrospective action from Sprint 2:** the midpoint check of §1.4 on 2026-12-06, and the review demonstration script prepared during the last week, before 2026-12-12. The result is checked in the Sprint 3 retrospective (#190).

## 2. Work log

Each entry records the completed work, the next action and any blockers.

### 2026-11-29

- **Done:**
  - Sprint 3 planning (§1): the six stories of [planning.md](../planning.md) §2.5 selected (24 points), capacity checked against the velocities of 26 and 23 points, task sequence, decisions on the Sprint 2 Review findings and the midpoint check.
  - Extra story US-27 (#275) and its tasks (#276–#279) created in the backlog; [backlog.md](../backlog.md), [tasks.md](../tasks.md), [estimation.md](../estimation.md), [planning.md](../planning.md) §2.7 and [github-project.md](../github-project.md) updated.
  - T-02.7 (#280) created and assigned to Sprint 3; #280 and #74 moved to *Ready*.
  - #280 T-02.7, from the Sprint 2 Review feedback: each availability row of the doctor registration and edit forms states "Start and end on the half hour (:00 or :30)." under its time fields, linked to both fields for screen readers (also next to a row's error). The time fields keep their 30-minute step; the AM/PM display, which follows the browser and the operating system, is documented in `docs/development/running-locally.md`. Checked in Chromium at 1000 px and 320 px.
- **Next:** US-04 from #74 T-04.1, the appointment model and migration.
- **Blockers:** none.

### 2026-12-01

- **Done:**
  - #74 T-04.1, the appointment model and migration `0006`: patient, doctor, the hospital's local date and start time, a required administrative reason and the status (scheduled, completed, cancelled). Product Owner decisions for US-04: an appointment takes one 30-minute slot of the availability grid; the date and time are local, like the weekly availability; the reason is required (up to 200 characters) and past dates and times are refused by the booking rules (#75). The database keeps the start on the half hour and refuses a second scheduled appointment for the same doctor and slot with a partial unique index, which also protects concurrent bookings; cancelled and completed appointments release the slot. Applied, rolled back and applied again on a clean Compose stack.
  - #75 T-04.2, the booking rules in `app/appointments.py`: an active patient and an active doctor, a valid date and a start on the half hour, a required reason of up to 200 characters, and a slot that has not passed, lies entirely within one of the doctor's weekly ranges for that weekday and is not held by another scheduled appointment of the doctor (cancelled and completed appointments release it). Every invalid field is reported at once; the slot is checked only when its parts are valid, and the current local time is given by the caller. Checked inside the running stack with a doctor and a patient registered through the API.
  - #81 T-04.8, the unit tests of the booking validator: the slot decision of #75 is now a pure function (`slot_error`), given the doctor's weekly ranges and the day's appointments, and the database query is separate (`booked_slots`), with the same behaviour. 35 unit tests without a database cover the availability boundaries (the first and last slot of a range, a slot starting where a range ends, adjacent ranges, a range ending off the grid, midnight), past slots to the minute, conflicting and adjacent slots, and cancelled and completed appointments releasing the slot.
  - #76 T-04.3, booking through `POST /api/appointments` for receptionists and administrators (doctors HTTP 403): the rules of #75, then the insert in one transaction with the status `scheduled`. If another booking takes the slot between the check and the insert, the partial unique index of #74 refuses it; the transaction is rolled back and the conflict is reported with the same message. Product Owner decision: the hospital's time zone is Europe/Zagreb, configurable with `HOSPITAL_TIMEZONE` (Compose and `.env.example`); it only decides what "now" is, and appointment times stay local. Checked with curl in a running stack.
  - #78 T-04.5, the acceptance, concurrency and access tests of US-04: 23 tests through the API, mapped in `docs/test-records/us-04-automated-tests.md`. The concurrency test commits its data and sends two real requests at the same time, each with its own database session, held until both have read the slot as free: one is booked, the other refused with the conflict message, and one appointment is stored (five runs in a row passed). It also covers the retention of appointments after a doctor update, left open by US-13.
  - #77 T-04.4, the booking pages: the appointments area becomes a page for receptionists and administrators, with "Book an appointment" and the confirmation of a booking (doctors keep the placeholder until US-05). The form at `/appointments/new` offers only active patients and doctors, by name, with the doctors' weekly availability in a collapsible list; it applies the rules of #75 with the hospital clock, keeps the values and identifies every field after an error, says when there is no active patient or doctor, and redirects to the confirmation (Post/Redirect/Get). Checked in Chromium at 1000 px and 320 px; at 320 px the closed patient select cuts long names, which the open list shows in full.
  - Lab 9 (Continuous Delivery: deployment strategies) planned like Lab 8 in Sprint 2, without story points: Task 7 in this project as #289 (`test` and `prod` environments with a verified regular deployment and rollback), #290 (blue-green deployment), #291 (a continuous-delivery job with an ephemeral environment) and #292 (`docs/deployment.md` with the strategy choice and the rollback procedure); the report of Tasks 0–6, carried out in `deploy-demo`, is #293. The Product Owner keeps the 24 points of the sprint and does Lab 9 in the first week, after US-04; the midpoint check of §1.4 stays as planned.
  - #79 T-04.6, the end-to-end test of US-04 in Chromium: a receptionist registers two patients, books the first one from the navigation (the doctors' availability visible in the form) and sees the confirmation; the second one in the same slot is refused with the conflict at the start time and the values kept; the last slot of the morning (11:30) is then booked. Doctors are refused. The test books the next Monday at least two days ahead and deletes its appointments before its patients and doctor.
  - #80 T-04.7, the manual checks of the booking form (`docs/test-records/us-04-manual-checks.md`): 17 of 17 pass in Chrome on Windows 11, run by the Product Owner on 2026-12-01 against `main` at `4e3081b`: the empty selectors, the messages for missing fields, the conflict, outside-availability and past-date messages, the keyboard, a narrow window and the doctor refused. The request log and the database confirmed the submissions. Before the run, an orphaned container of an older version held port 8000 inside WSL; it was stopped. With it, every task of US-04 is done.
  - US-04 (8 points) closed after every criterion was checked, with the image `sha-f157b2f` (`0.4.0-dev.174`) published and verified; the sprint has 8 of 24 points done.
  - #289 LAB9-07a, deployment environments: `deploy/compose.yml` runs one environment as its own Compose project (`hospital-test` on port 8101, `hospital-prod` on 8100) with its own database and the image published to GHCR, a readiness check on `/health` defined in the Compose file so that it also applies to versions published before it, and the migrations applied before the application starts. `deploy/deploy-regular.sh <version> [test|prod]` deploys, waits for the health check, sends a smoke test, records the version in `deploy/.deployed-<environment>` and rolls back on failure. Evidence in `docs/labs/lab09-delivery/evidence/`: `0.3.0` deployed to both environments and `0.4.0-dev.174` promoted from `test` to `prod`; two regular deployments with 3.2 s and 3.6 s without an answer; a release that never becomes healthy (`deploy/broken.Dockerfile`, local only) rolled back automatically after about 58 s without service; and a finding for the strategy choice: `0.3.0` cannot be deployed over a database migrated to `0006`, because its migration step does not know that revision, so the script rolled back.
  - #290 LAB9-07b, the blue-green deployment: `deploy/bluegreen.yml` runs the environments blue and green on one database behind nginx (port 8110, the `X-Environment` header names the environment that answered); `deploy/deploy-bluegreen.sh` applies the migrations of the new version, deploys it to the idle environment, checks it through its own port and only then switches with `deploy/switch.sh` (a graceful nginx reload). Evidence in `docs/labs/lab09-delivery/evidence/`: a switch under traffic with 400 requests and none failed, a rollback in 2.8 s without failed requests, and a release that never becomes healthy refused before the switch while users kept receiving answers. A finding of the sessions test: the CSRF key was generated per process, so a form opened on one environment was refused (HTTP 403) by the other after a switch, although the session itself was kept in the database. The key can now be shared with `CSRF_SECRET` (`app/csrf.py`), required by the blue-green environments; with it, the same form was accepted (HTTP 303) in images built from this branch.
  - #291 LAB9-07c, the `Deploy (ephemeral)` job of `ci.yml`: after `Publish` and `Verify image` on `main`, it deploys the published image by its commit tag to an environment that exists only on the runner, with a `.env` generated in the run: a regular deployment to `test`, verified by its health check and smoke test, then a blue-green deployment from the `latest` release to the new version with the probe running, which fails the job on any failed request. The environment is always removed and the probe logs kept as an artifact; pull requests never deploy, and a manual run can deploy another version (`deploy_version`). The job was simulated locally step by step in a copy of the repository: `sha-d1b12aa` deployed with 159 requests and none failed, and a missing version failed the deployment step while the removal still ran.
  - #291 checked on `main`: run 46754282271 deployed `sha-934466f` to the ephemeral environment (131 requests, none failed); its first attempt was cancelled because `Publish` never started and timed out after 15 minutes, a runner delay, and the failed jobs were run again.
  - #292 LAB9-07d, `docs/deployment.md`: what is deployed, the environments, the regular and blue-green strategies justified with six criteria, why not canary, rolling or A/B testing and when that would change, expand/contract for the shared database (including why a version older than the schema cannot be deployed), the evidence, and the rollback procedure for one person at 3 a.m. The procedure was followed as written: the first run worked, but its step 6.1 showed `live: green` while a request was still answered by blue, because nginx's old workers finish for about 0.2 s after a reload; 6.1 was revised to send several requests and explain the difference, and the revised procedure was followed again from the start. `docs/tooling.md` and `docs/architecture.md` no longer say that there is no deployment.
  - #293 LAB9-REPORT, `docs/labs/lab09-delivery/report.md`: the report of Lab 9, Tasks 0–6, carried out by the Product Owner in `ceciliagalvaoo/deploy-demo` on 2026-12-01 and written by her. It was checked against that repository before it was added: the 26 evidence files it links exist, the three GitHub Actions runs have the results it describes, and the numbers checked (downtime, affected requests, rollback times, z values, CI results) appear in the evidence files. A short section points to Task 7 in `docs/deployment.md`. With it, Lab 9 is done.
- **Next:** US-05 (#83–#86), the doctor's own appointment list.
- **Blockers:** none. The local test environment had been removed with the session's temporary files and was recreated from `requirements-dev.txt`; port 5433 was taken on the host, so the test database ran on port 5434 (`TEST_DB_PORT` and `TEST_DATABASE_URL`).

### 2026-12-02

- **Done:**
  - #83 T-05.1, the appointments each account may see (`app/appointments.py`): a doctor sees only the appointments of their own profile, by date and time with every status, and none when the account has no profile; receptionists and administrators see all of them (RBAC matrix). `GET /api/appointments` lists them and `GET /api/appointments/<id>` returns one: a doctor asking for another doctor's appointment receives HTTP 403, also through a direct request (docs/requirements.md §2.4). Checked with curl in a running stack with two doctors.
  - #84 T-05.2, the appointment list in the appointments area: doctors see only their own appointments, by date and time with the 30-minute slot, the patient, the reason and the status, an empty state and a notice when their account has no profile (the placeholder is gone). Receptionists and administrators see every appointment with its doctor under the booking link, which the RBAC matrix allows and the cancellation of US-12 will use; the booking confirmation highlights the new appointment and is never shown to doctors. Checked in Chromium at 1000 px and 320 px as a doctor and as a receptionist.
  - #85 T-05.3, the scoping and access tests of US-05: 21 tests, each list through the API and the page, mapped in `docs/test-records/us-05-automated-tests.md`: each doctor sees a separate list with every status, query parameters such as `?doctor_id=` cannot widen it, every appointment of another doctor is refused by its id (HTTP 403), a doctor account without a profile sees none, and no session or a deactivated doctor gets HTTP 401. Six faults each fail them.
  - #86 T-05.4, the end-to-end test of US-05 in Chromium: two doctors with their own appointments log in one after the other, and each sees from the navigation only their own patients with the date, the slot and the status, and no booking link; the first doctor's browser session requesting the second doctor's appointment by its id is refused with HTTP 403. With it, every task of US-05 is done.
  - US-05 (2 points) closed after every criterion was checked, with the image `sha-469c487` (`0.4.0-dev.193`) published, verified and deployed to the ephemeral environment; the sprint has 10 of 24 points done.
  - #104 T-06.1, opening a patient's record: `GET /api/patients/<id>` for every role. Product Owner decision: a scheduled or completed appointment relates a doctor to a patient, a cancelled one does not. A doctor without that relationship receives HTTP 403, also for an id that does not exist, so that an altered identifier does not reveal which records exist; receptionists and administrators open any record (HTTP 404 when unknown). Checked with curl in a running stack.
  - #105 T-06.2, the patient view for doctors: in their appointment list, the patient's name links to `/records/patients/<id>` when the patient has a scheduled or completed appointment with them (not when the only one was cancelled). The page, in the medical records area, shows the record and the doctor's own appointments with the patient, read-only; without the relationship, and for an unknown id, "Access denied" explains that only patients with an appointment can be opened (HTTP 403). Receptionists and administrators keep `/patients/<id>`. Checked in Chromium at 1000 px and 320 px.
  - #106 T-06.3, the authorisation tests of US-06: 20 tests, each through the API and the doctor's record page, mapped in `docs/test-records/us-06-automated-tests.md`: scheduled and completed appointments give access, a patient of another doctor and a cancelled appointment do not, cancelling the last appointment ends the access, and altered identifiers (other patients and a missing id) get the same HTTP 403, so that the answer does not reveal which records exist. Six faults each fail them.
  - #107 T-06.4, the end-to-end test of US-06 in a browser: a doctor opens an assigned patient's record from their appointment list and sees only their own appointments with the patient, and is refused another doctor's patient and a missing id through direct requests (page and API). The first run showed that a page listing other doctors' appointments would pass, because the synthetic patient saw only one doctor; the test now books the patient with the second doctor too. Six faults each fail it.
  - Product Owner decision: the midpoint check of 2026-12-06 (§1.4) is recorded in the work log with the first task of US-07 rather than in a pull request of its own.
  - US-06 (3 points) closed after every criterion was checked, with the image `sha-b078bc9` (`0.4.0-dev.201`) published, verified and deployed to the ephemeral environment.
- **Next:** US-07 (#109–#114).
- **Blockers:** none.

### 2026-12-06

- **Done:**
  - Midpoint check (§1.4, the improvement action of the Sprint 2 retrospective): US-04 (8), US-05 (2) and US-06 (3) are done, 13 of the 24 forecast points, which meets the midpoint target of 13 points and is above the 12-point threshold, so the scope is not re-planned. Remaining: US-07 (5), US-08 (3) and US-12 (3), 11 points in 14 tasks. Recorded with #109 on 2026-12-09, by the Product Owner's decision of 2026-12-02.
- **Next:** US-07 (#109–#114).
- **Blockers:** none.

### 2026-12-09

- **Done:**
  - Lab 10 (a complete CI/CD pipeline with GitHub Actions) planned like Labs 8 and 9, without story points: #309 (scripts and CI stages), #310 (end-to-end tests against the running container), #311 (secrets, variables and environments), #312 (reusable deployment workflow and release bundle, Options A and D of the lab), #313 (full lifecycle and failure drills) and #314 (pipeline documentation, maintenance and the report), in Sprint 3. The release of Sprint 3 (`v0.4.0`, #190) serves as the release steps of #313.
  - #109 T-07.1, the medical record model and migration `0007`: one record per appointment with the visit date, the diagnosis and the notes, its patient and doctor kept equal to the appointment's by a composite foreign key, and records, appointments, patients and doctors that cannot be deleted. Product Owner decisions for US-07: the diagnosis (up to 200 characters) and the notes (up to 4000) are required, the visit date lies between the appointment's date and today, and a saved record is never changed. The migration was applied, rolled back and applied again on a clean development database.
  - #110 T-07.2, recording a consultation (`app/consultations.py`, `POST /api/appointments/<id>/consultation`): only the appointment's doctor, only while it is scheduled; the visit date between the appointment's date and today, a required diagnosis and notes, every invalid field reported at once. The appointment row is locked, and the record and the status `completed` are saved in one transaction, so a second submission is refused (HTTP 409) and a failed save leaves the appointment scheduled. Checked with curl in a running stack.
  - #111 T-07.3, the consultation form: in a doctor's appointment list, each scheduled appointment from its date on links to "Record consultation" (with the patient, date and time for screen readers). The form shows the patient and the appointment, prefills the visit date with the appointment's date, and states that the record cannot be changed afterwards; invalid fields are reported and kept, and completing it returns to the list with the confirmation "Consultation recorded … The appointment is completed." Another doctor's appointment answers "Access denied", and a completed or cancelled one explains why it cannot be recorded. Checked in Chromium at 1000 px and 320 px.
  - #112 T-07.4, the tests of US-07: 35 tests, each through the API and the form, mapped in `docs/test-records/us-07-automated-tests.md`: required fields and limits, the visit date, ownership (refused for the role before any ownership check), duplicate and simultaneous completions (one record), cancelled appointments and atomic persistence. Eight faults each fail them; removing only the lock does not, because the unique record per appointment still decides, so the lock is tested with the cancellation of appointments (#95). The third criterion of US-07 (the consultation shown in the patient's history) is delivered by US-08, so US-07 is closed with it.
  - #113 T-07.5, the end-to-end test of US-07 in a browser: a doctor opens "Record consultation" from their appointment list, submits without a diagnosis (error, focus on the field, notes kept), completes the consultation and sees the confirmation with the appointment completed, also through the API and in the database; the form cannot be submitted again, and another doctor is refused. The `two_doctors` fixture now also deletes the medical records. Six faults each fail it.
  - #114 T-07.6, the manual checks of US-07 in `docs/test-records/us-07-manual-checks.md`: the labels and hints of the clinical fields, the validation messages, the completion, other roles, keyboard and a small window, 19 of 19 pass in Chrome on a clean stack, with the request log and the database confirming the steps; no defect. US-07 stays open until its third criterion, the consultation in the patient's history, is delivered by US-08 (#117).
  - #116 T-08.1, the medical history retrieval of US-08: `app/medical_history.py` and `GET /api/patients/<id>/medical-history`, for doctors with a scheduled or completed appointment with the patient (the US-06 rule). Decisions of the Product Owner for US-08: a doctor reads every record of the patient, also those of other doctors with the author of each, and the history runs from the oldest visit to the most recent. 15 tests; a surviving mutation showed that a separate role guard in the module was redundant, because other roles have no doctor profile and are refused by the same rule, so it was removed.
  - #117 T-08.2, the medical history page `/records/patients/<id>/history`, linked as "Read the medical history" from the patient's record: one card per consultation, oldest first, with the diagnosis, the notes (line breaks kept), the doctor and the time recorded in hospital time, and the empty state "No medical records yet". 11 tests; eight faults each fail them. Checked in Chromium at 1000 and 320 px wide without horizontal scrolling. It delivers the third criterion of US-07, the consultation shown in the patient's history, so US-07 is closed with it.
  - US-07 (#108) closed with its evidence after #117: 18 of 24 points done.
  - #118 T-08.3, the tests of US-08: 26 tests, each through the API and the page, mapped in `docs/test-records/us-08-automated-tests.md`: chronological order of five records by two doctors, a consultation recorded through the application appearing in the history, the empty history, and refusal for receptionists, administrators, unrelated doctors, a cancelled-only relationship, a doctor without a profile, an unknown patient and a cancelled relating appointment, with no clinical text returned. Ten faults each fail them; the same-day order first survived because the record saved first was also inserted first, so the test data now inserts them in the opposite order.
  - #119 T-08.4, the end-to-end test of US-08 in a browser: a doctor opens Ana's empty history from her record, records a consultation from the appointment list and reads it in the history, with the notes' line breaks and the author; a second doctor with an appointment with Ana reads the same record, and a doctor without an appointment with the patient is refused. Six faults each fail it.
  - US-08 (#115) closed with its evidence after #119: 21 of 24 points done.
  - #93 T-12.1, cancelling an appointment: `cancel_appointment` in `app/appointments.py`, `POST /api/appointments/<id>/cancel` for receptionists and administrators, and migration `0008` with who cancelled an appointment and when. Decisions of the Product Owner for US-12: any scheduled appointment can be cancelled, also a past one without a consultation, and the hospital keeps who cancelled it and when. One `UPDATE … WHERE status = 'scheduled'` makes a concurrent consultation and cancellation exclusive. 18 tests; migration up, down and up on a clean database. Removing the commit of the cancellation does not fail them, because the tests share one session; it is left to the concurrency test of #95, which runs against the committed database.
  - #94 T-12.2, the cancellation pages: a "Cancel" link on each scheduled appointment of the list for receptionists and administrators, the confirmation page `/appointments/<id>/cancel` with the appointment and what cancelling does ("Cancel appointment" or "Keep the appointment"), the confirmation in the list, and "Cancelled by <login>, <date> <time>" in hospital time for every cancelled appointment. Completed and cancelled appointments explain why they cannot be cancelled (HTTP 409). 15 tests; eleven faults each fail them. Checked in Chromium at 1000 and 320 px wide without horizontal scrolling.
  - #95 T-12.3, the tests of US-12: 20 tests, each through the API and the pages, mapped in `docs/test-records/us-12-automated-tests.md`: the cancelled appointment retained with who and when, a past appointment cancelled, the slot refused before and booked again after the cancellation, completed and cancelled appointments refused, a cancelled one not completed afterwards, doctors refused. Two tests run against the committed database: a cancellation sent while a consultation holds the appointment's lock waits and is refused, and two simultaneous cancellations cancel once. Eight faults each fail them, among them the missing commit of #93 and the missing lock of #112 that the earlier tests could not catch.
  - #96 T-12.4, the end-to-end test of US-12 in a browser: a receptionist books Ana, sees the slot refused for Bruno, opens the cancellation, keeps the appointment, then cancels it and sees it kept with who cancelled it, and books Bruno in the released slot; a doctor with a scheduled appointment has no cancel link and is refused. Six faults each fail it; the doctor's link first survived, because the doctor of the test had no appointments.
- **Next:** close US-12 (#92) with its evidence (24 of 24 points), then the Lab 10 tasks (#309–#314).
- **Blockers:** none.

### 2026-12-10

- **Done:**
  - US-12 (#92) closed with its evidence after #96, on `main` run 48426457634 and the image `0.4.0-dev.229`: 24 of 24 points done.
  - #309 LAB10-01, the commands of the pipeline as scripts and continuous integration in stages (Lab 10, Tasks 0 and 1):
    - `ci/build.sh` (dependencies, compilation and import; `image` builds the Docker image), `ci/test.sh <unit|integration|e2e|smoke|published>` and `ci/coverage.sh`;
    - the workflow builds and tests only through them, in the stages `Version → Build → Unit tests ∥ Integration tests → Coverage`, with `Lint`, `E2E` and `Container` beside them. The version is computed once, and a pull request gets an `X.Y.Z-ci.N` version without image names;
    - the coverage gate of 100 % now combines the two test jobs, and fails at 61.5 % on the unit tests alone;
    - the six local checks and the design table are in `docs/pipeline.md`;
    - the ruleset of `main` now requires the eight pull-request jobs: `Version`, `Lint`, `Build`, `Unit tests`, `Integration tests`, `Coverage`, `E2E` and `Container`. Before, it required `Lint`, `Tests`, `E2E` and `Container`;
    - a unit test broken on the throw-away pull request #330 failed `Unit tests`, while `Integration tests`, `E2E` and `Container` still ran and `Coverage` was skipped, and blocked the merge. `gh run view --log-failed` and `gh run rerun --failed` were used on it, and the evidence is in `docs/pipeline.md` §5.
  - #310 LAB10-02, the end-to-end tests against the running container (Lab 10, Task 2):
    - `Container` hands the image it built and tested to `E2E` on every run. `E2E` loads it into the runner's Docker, starts it with `ci/container.sh` against the test database, waits for `/health` and runs the browser tests through `BASE_URL`, printing the container log when they fail;
    - without `BASE_URL`, the tests still start the application in the test process, so they run locally as before;
    - locally against the container: 43 passed. The first attempt reached the development stack on port 8000 instead of the container, which could not bind the port, so the script now refuses a port that already answers and accepts `PORT`;
    - the labels of the image pushed from `main` were read back with `docker image inspect`.
  - #311 LAB10-03, secrets, variables and environments (Lab 10, Task 3):
    - an environment secret `CSRF_SECRET` with a different value in `test` and in `production`, created by `openssl rand` straight into `gh secret set`, and the repository variable `DEPLOY_RUNNER=ubuntu-latest`;
    - a throw-away workflow on a branch printed them. The secret was masked, the hashes differed between the environments, and the `production` job waited for the approval. The workflow, its branch and its tag were then deleted;
    - the same tag ran the release workflow, which refused it as not a version without publishing;
    - a contract test keeps every pull-request check free of secrets and environments, and the inventory and the protection rules are in `docs/pipeline.md` §7.
  - #312 LAB10-04, the reusable deployment workflow and the release bundle (Lab 10, Tasks 4 and 5):
    - `.github/workflows/deploy.yml` deploys one published version to one environment, with that environment's `CSRF_SECRET` and protection rules, on `DEPLOY_RUNNER`. It fails at once without the secret, verifies the deployment, rolls back when the verification fails, and removes an ephemeral environment;
    - `ci.yml` calls it after `Verify image`, deploying to `test` with the blue-green switch of Lab 9. `release.yml` calls it after `Promote`, a release candidate to `test` and a release to `production`, and attaches `compose.yml`, `deploy-regular.sh`, `lib.sh` and `env.example` to the GitHub Release;
    - checked locally with `sha-c6836f9`: the deployment, the rollback of a version that never becomes healthy, and a deployment from the bundle files alone. A first attempt with `sha-f133548` failed only because the run of `main` had not published it yet;
    - the runs of the workflow are recorded with #313, once it is on `main`.
  - #313 LAB10-05, the failure drills and the timing (Lab 10, Task 6):
    - `deploy.yml` from `main` deployed `sha-e3b4f57` to `test`. Its drills failed as designed: a missing secret at the first check, and a version that never became healthy, which was rolled back;
    - the throw-away pull request #335 broke the pipeline with a compile error, a broken Dockerfile and a failing end-to-end test, each blocking the merge with only the dependent jobs skipped. Two pushes in a row cancelled the first run;
    - a tag on its untested commit was refused by `Promote`; it was deleted, like the drill tags of #311;
    - `--log-failed`, `rerun --failed`, a debug re-run and annotations were each used;
    - the timing showed bcrypt at cost 12 in nearly every integration test as the bottleneck. The tests now hash with cost 4, except where the cost is checked: the run of a pull request went from 11 min 36 s to 3 min 29 s;
    - the drills and the timing are in `docs/pipeline.md` §9.
  - #312, the release candidate `v0.4.0-rc.1` on the merge of #334:
    - `Promote` named `sha-61f76e3` with no rebuild (same digest), deployed it to `test`, and made a pre-release with the deployment bundle;
    - `deploy.yml` from the tag waited for the approval of `production`, then deployed it;
    - the bundle alone, downloaded into an empty folder, deployed it on a development computer;
    - the runs are in `docs/pipeline.md` §8, and #312 is closed.
  - `main` after #334 took 5 min 56 s from the push to the deployment in `test`, against 13 min before the faster tests.
  - #314 LAB10-06, the documentation, the maintenance and the report of Lab 10 (Task 7):
    - `docs/pipeline.md` now covers the nine points of Task 7.1: an overview with a diagram and the workflows, the data flow, how to switch the deployment option, how to release, how to roll back in each environment, and the troubleshooting of the drills;
    - Dependabot checks the actions weekly, every artifact has a retention (1 day for the image, 14 for the reports; a contract test enforces it), and the README shows the status badge of `CI` on `main`;
    - the bundle of `v0.4.0-rc.1` deployed `test` and `production` side by side, both `/health` 200;
    - the report `docs/labs/lab10-cicd/report.md` answers the questions of every task. The step `v0.4.0` of its lifecycle table is added with the release (#190).
- **Next:** #190, the review and retrospective of Sprint 3 and the release `v0.4.0`.

### 2026-12-12

- **Done:**
  - #190 SPRINT3-02, the review and retrospective of Sprint 3 (§3 to §5): the demonstration to a classmate at 10:00 with no defect found and feedback 9/10, every story accepted, velocity 24 of 24, three findings for the Sprint 4 planning (a calendar view, the filters of US-19 and addenda to clinical records), and `docs/architecture.md` brought up to date with the appointments, the clinical records and the pipeline of Lab 10.
- **Next:** the release `v0.4.0-rc.2` and `v0.4.0` on the merge commit of this review; then the Sprint 4 planning (#191), which also adds the release `v0.4.0` to the lifecycle table of the Lab 10 report (`docs/labs/lab10-cicd/report.md`, Task 6.1).
- **Blockers:** none.

## 3. Increment

The increment of Sprint 3 adds the appointment and clinical workflow to the administrative functions of Sprints 1 and 2:

- receptionists and administrators book appointments within the doctors' weekly availability, refused when they conflict, and cancel them while keeping their history;
- doctors see only their own appointments, open the records of their patients, record consultations that complete an appointment, and read their patients' medical histories.

Each area has a JSON API and pages that share the same rules, and access is checked on the server for every request. The implemented architecture is documented in [docs/architecture.md](../architecture.md).

| Story | What it added | Pull requests | Documentation |
| --- | --- | --- | --- |
| US-04 (#73), 8 points | Appointment table and migration `0006`, the booking rules (a 30-minute slot within the availability, not in the past, a required administrative reason), creation in one transaction with a partial unique index against double booking, the booking form, unit, acceptance, concurrency, end-to-end and manual tests | #283, #284, #285, #286, #287, #288, #294, #295 | [testing/us-04-automated-tests.md](../test-records/us-04-automated-tests.md), [testing/us-04-manual-checks.md](../test-records/us-04-manual-checks.md) |
| US-05 (#82), 2 points | The appointments each account may see: a doctor only their own, receptionists and administrators all; the doctor's appointment list | #301, #302, #303, #304 | [testing/us-05-automated-tests.md](../test-records/us-05-automated-tests.md) |
| US-06 (#103), 3 points | A doctor opens a patient's record only with a scheduled or completed appointment with the patient; the record page linked from the doctor's list | #305, #306, #307, #308 | [testing/us-06-automated-tests.md](../test-records/us-06-automated-tests.md) |
| US-07 (#108), 5 points | Medical record table and migration `0007`, recording a consultation that completes the appointment in one transaction, the consultation form, and records that are never changed | #315, #316, #317, #318, #319, #320 (the history of its third criterion in #322) | [testing/us-07-automated-tests.md](../test-records/us-07-automated-tests.md), [testing/us-07-manual-checks.md](../test-records/us-07-manual-checks.md) |
| US-08 (#115), 3 points | A patient's medical history for authorised doctors, oldest visit first, with the author of each record, and its page with an empty state | #321, #322, #323, #324 | [testing/us-08-automated-tests.md](../test-records/us-08-automated-tests.md) |
| US-12 (#92), 3 points | Cancellation by receptionists and administrators with migration `0008` (who cancelled and when), the confirmation page, the released slot booked again, and the exclusion of a concurrent consultation | #325, #326, #327, #328 | [testing/us-12-automated-tests.md](../test-records/us-12-automated-tests.md) |

The routes and pages of every story are described in [running-locally.md](../development/running-locally.md), and the decisions of the Product Owner in [architecture.md](../architecture.md) §3.

**Work done during the sprint outside the increment and the velocity:**

- the half-hour hint of the availability, #280 (PR #282), from the feedback of the Sprint 2 review;
- Lab 9, Task 7 (#289–#293, PRs #296–#300): the `test` and `prod` environments, blue-green deployment, the deployment job and the rollback procedure;
- Lab 10 (#309–#314, PRs #329, #331–#334 and #336): the pipeline in stages run by the scripts of `ci/`, the end-to-end tests against the container, the environment secrets, the reusable deployment workflow with the release bundle, eight failure drills, tests three times faster, and the release candidate `v0.4.0-rc.1`;
- the planning record #189 (PR #281) and this review (#190).

**Evidence shown in the review** ([planning.md](../planning.md) §2.5):

| Evidence | Where |
| --- | --- |
| Booking and the refusal of conflicting bookings | Live demonstration (§4.2) |
| Concurrent booking | `test_two_concurrent_bookings_of_one_slot_create_one_appointment`, run during the demonstration against the committed test database: two simultaneous bookings of one slot create one appointment. Also in every CI run |
| Doctor-specific access, and negative authorisation | Live demonstration: a doctor sees only their own appointments and is refused a patient without an appointment; receptionists and administrators are refused the medical history. The acceptance tests of each story assert HTTP 401 and 403 through the API and the pages |
| Consultation completion and the medical history | Live demonstration |
| Cancellation | Live demonstration: an appointment cancelled with who and when, and its slot booked again |
| A successful pipeline run | Run [48547343655](https://github.com/ceciliagalvaoo/hospital-devops/actions/runs/48547343655) on `main` at `01e83a5`: every job passed, up to `Deploy to test` |
| A published image linked to its commit | `ghcr.io/ceciliagalvaoo/hospital-devops:sha-01e83a5` (`0.4.0-dev.249`), the image tested by `Container` and `E2E`, verified by an anonymous pull |
| Test results | In run 48547343655: 297 unit tests passed and 1 skipped; 971 integration tests passed; 100 % line and branch coverage of `app/` (1610 statements, 280 branches); 43 end-to-end tests passed and 1 skipped, against the container; 10 smoke tests and black-box journeys; 7 published-image tests |
| A release candidate, approved for production | `v0.4.0-rc.1` (2026-12-10): promoted without a rebuild, deployed to `test`, a pre-release with the deployment bundle, and deployed to `production` after the approval ([pipeline.md](../pipeline.md) §8) |

## 4. Sprint Review

Held on 2026-12-12. The application was demonstrated at 10:00 to a classmate who had seen and tested the previous sprints (about 30 minutes). The demonstration followed a script prepared for the review evidence of [planning.md](../planning.md) §2.5, ran on the developer's computer with the Docker Compose stack at `01e83a5` and the seeded development accounts, and ended with a short interview.

### 4.1 Stories

| Story | Points | Acceptance criteria and Definition of Done | Result |
| --- | --- | --- | --- |
| US-04 Schedule an appointment | 8 | All met, including the manual checks of the form and the concurrent booking | Accepted, closed |
| US-05 View my appointments | 2 | All met | Accepted, closed |
| US-06 Open a patient's record | 3 | All met | Accepted, closed |
| US-07 Record a consultation | 5 | All met; the third criterion, the consultation in the patient's history, delivered by US-08 (#117) | Accepted, closed |
| US-08 Read previous medical records | 3 | All met | Accepted, closed |
| US-12 Cancel an appointment | 3 | All met, including the concurrent consultation and cancellation | Accepted, closed |

The Sprint 2 finding about US-13 is also closed: the acceptance tests of booking (#78) update a doctor and keep the doctor's existing appointments.

**Velocity:** 24 of 24 forecast points ([planning.md](../planning.md) §2.1). No work returns to the backlog, and no story is re-estimated. The measured velocities are 26, 23 and 24 points, 24.3 on average: the capacity reference for Sprint 4, whose projected 29 points ([planning.md](../planning.md) §2.6) are above it.

### 4.2 Demonstration and feedback

Each step of the demonstration worked as expected; no defect was found. The validation messages of the refused bookings and the refused accesses were the ones the rules define. The classmate's feedback, in summary:

- **Clear:**
  - the whole care flow, from the receptionist booking an appointment to the doctor completing it and reading the patient's history;
  - the different permissions of each role;
  - how two appointments for the same slot are prevented.
- **Confusing:**
  - changing the patient's id in the URL to show the refused access was technical, although it helped to understand the security;
  - seeing the appointments only as a list makes the free slots hard to find.
- **Missing:**
  - rescheduling an appointment directly, without cancelling it and booking another;
  - a calendar, or filters by date and doctor, to organise the agenda;
  - a way for the doctor to add a correction to a clinical record without removing the original.
- **Trust:** high, especially after the concurrent-booking test and the restrictions on the medical records. The main concern is a doctor recording wrong information without a way to add a correction afterwards.
- **Evolution since Sprint 2:** large. The earlier sprints were about accounts and administration; now a complete visit can be followed from the booking to the clinical record, closer to a system a hospital could use day to day.
- **Overall:** 9/10. The functions are well integrated and the security mechanisms inspire confidence; rescheduling and a more intuitive view of the agenda would make it more complete.

### 4.3 Backlog changes

| Finding | Decision |
| --- | --- |
| Rescheduling without cancelling and booking again | Already planned: US-11, Sprint 4 ([planning.md](../planning.md) §2.6) |
| Filters of the agenda by date and doctor | The optional story US-19 exists; its priority is decided in the Sprint 4 planning (#191) |
| A calendar view of the appointments | New story to write and estimate in the Sprint 4 planning (#191) |
| A correction added to a clinical record, keeping the original | New story to write and estimate in the Sprint 4 planning (#191): an addendum linked to the record, which itself stays unchanged (decision of 2026-12-09, #109) |
| Changing the id in the URL was technical | No change: it was used only to show the access check of the server |

## 5. Sprint Retrospective

Held on 2026-12-12, after the review.

**What went well**

- All 24 forecast points were done, together with the half-hour hint from the Sprint 2 review, Lab 9 Task 7 and the whole of Lab 10, working one task at a time through the full cycle.
- The midpoint check worked as planned: on 2026-12-06, 13 of the 24 points were done, the target, so the scope was kept.
- Testing against the committed database found what the earlier tests could not: the tests of #95 failed without the commit of #93 and without the lock of #112, which the tests that share one session had let through. Mutation checks in every task showed the tests fail when the behaviour breaks.
- The pipeline is now in stages, each a script that runs the same way locally. Measuring it found the bottleneck: lowering the bcrypt cost of the tests made a pull-request run three times faster, from 11 min 36 s to 3 min 29 s.

**What went badly**

- The work was again concentrated at the end:
  - no task was done between 2026-12-03 and 2026-12-08;
  - US-07, US-08 and US-12, 11 points in 14 tasks, were all done on 2026-12-09, and the six Lab 10 tasks on 2026-12-10.

  The plan held, but with little margin.
- The integration tests took more than 10 minutes in every run for the whole sprint before anyone measured why; the cause was found only by the timing task of Lab 10.
- The pull request of a task opened with `gh issue develop` closed #312 on merge although its description said "Part of #312"; the issue had to be reopened until its evidence was recorded.
- The demonstration script was again prepared only on the day of the review.

**Blockers:** none stopped the work.

**Result of the Sprint 2 improvement action:** **half kept**.

- The midpoint check was kept: done on 2026-12-06 against its target, although recorded only with #109 on 2026-12-09.
- The demonstration script was not kept: it should have been ready during the last week, and was prepared on 2026-12-12.

**Improvement action for Sprint 4:** select the scope of the Sprint 4 planning (#191) within the measured velocity of 24 points instead of the projected 29, and prepare the review demonstration script by the midpoint check of Sprint 4, recording both in the work log on that day. The result is checked in the Sprint 4 retrospective (#192).
