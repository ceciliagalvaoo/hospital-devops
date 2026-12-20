# UI test plan

This document plans the browser tests of three user stories that go through the user interface, as Lab 12, Task 5 asks, and describes how the browser tests are structured. The tests themselves are in `tests/e2e/`. They use Playwright for Python with pytest-playwright; in CI they run in the `E2E` job against the container of the image built for the commit ([pipeline.md](pipeline.md)). Every test uses synthetic accounts, patients and doctors, created by fixtures and deleted afterwards. The mapping of every story to its tests is in [testing.md](testing.md) §2 and the `docs/testing/us-XX-automated-tests.md` records.

## 1. Structure of the browser tests

| Concern | How | Where |
| --- | --- | --- |
| Logging in once | The fixture `saved_logins` logs in once per role through the login form, at the start of the run, and saves each browser state (the session and CSRF cookies) to a file in pytest's temporary directory, never in the repository. `signed_in(role)` opens a page in a new browser context from that state, on the home page. It plays the role of a Playwright *setup project* | `tests/e2e/conftest.py` |
| Tests that keep an empty browser | The login and logout test, the account test that logs out, the tests of deactivated accounts and the tests with accounts created for themselves log in through the form. Logging out ends the session on the server, so a test that logged out of a saved session would log out every later test as well | `test_login_navigation.py`, `test_create_account_and_log_in.py`, `test_deactivate_account_and_refuse_access.py`, and the per-test doctors |
| Page objects | `LoginPage`, `AppointmentsPage` (the list, its confirmation, highlighted row and actions) and `AppointmentForm` (the booking and edit forms, which share their fields) hold locators and actions only; the assertions stay in the tests | `tests/e2e/pages.py`, used by `test_book_and_refuse_conflict.py`, `test_reschedule_appointment.py` and the `log_in` helper |
| Fixtures | The accounts per role, a unique patient name prefix, doctors with availability, appointments and clean-up in the right order (records, appointments, profiles, accounts, patients) | `tests/e2e/conftest.py` |
| Smoke subset | The marker `ui_smoke` selects the most important journeys: logging in per role, registering, searching and opening a patient, booking with a refused conflict, rescheduling and recording a consultation. The marker `smoke` belongs to the container tests | `pytest.ini` |
| Locators | By role and accessible name first, then by label and text. A `data-testid` is used only where no role, label or text identifies the element on its own: the current account in the header, the record number, a doctor's account and the count of scheduled appointments on the deactivation pages | `app/templates/` |
| Failures | A screenshot, a video and a trace of each failed test, uploaded by CI as the artifact `playwright-results` | `ci/test.sh` |

Run them against the test database ([development/testing.md](development/testing.md)):

```bash
pytest -m e2e                     # every browser test
pytest -m "e2e and ui_smoke"      # the smoke subset
```

Logging in once per role made the suite faster: 115 s for the 50 tests before the change and 84 s after it, on the developer's computer (2026-12-20); the smoke subset takes about 35 s.

## 2. US-04 — Schedule an appointment

**Scenario.** A receptionist registers two patients, opens *Appointments* from the main navigation and *Book an appointment*, books the first patient on the next Monday at 09:00 with the test doctor, then tries the second patient in the same slot, is refused, and books the last free slot of the morning instead. A doctor opens the appointments area and the booking form.

**Preconditions.** The saved login of the receptionist and of the doctor; a doctor profile available on Monday from 08:00 to 12:00 (`doctor_profile`); the patients registered through the form during the test; a Monday at least two days ahead, so that the slot has not passed in the hospital's time zone.

**Locators.** The navigation landmark `Main` and its link `Appointments`; the link `Book an appointment`; the form fields by label (`Patient`, `Doctor`, `Date`, `Start time`, `Reason`); the button `Book appointment`; the confirmation by the role `status`, the error summary by the role `alert`; the field error `#start_time-error`. Through `AppointmentsPage` and `AppointmentForm`.

**Passes when.** The first booking returns to the list with "Appointment booked: … from 09:00 to 09:30."; the conflicting booking keeps the form, with the title starting with "Error:", the message of the taken slot in the summary and at the field, the focus on the start time and the reason kept; the corrected booking succeeds; the database holds exactly the two scheduled appointments. The doctor has no booking link and receives "Access denied" with HTTP 403 at the form. Test: `test_book_and_refuse_conflict.py`.

## 3. US-11 — Update an appointment

**Scenario.** A receptionist books two patients on the next Monday, at 09:00 and 10:00, opens *Change* on the first from the list, tries the slot of the second, is refused, moves the appointment to 11:00, and then corrects its reason without moving it. The doctor of the appointment opens their list and the edit form.

**Preconditions.** The saved login of the receptionist; the doctor profile available on Monday mornings; the doctor's own account, logged in through the form (`unlinked_doctor_account`), since it is created for the test; the appointments booked through the form, and for the doctor's case written to the database.

**Locators.** The link named "Change the appointment of <patient>, <date> <time>", unique per appointment, with its visually hidden text; the form fields by label and the button `Save changes`; the confirmation by role `status`, the highlighted row `tr.highlight`. Through `AppointmentsPage` and `AppointmentForm`.

**Passes when.** The form is filled in as the appointment was booked; the conflicting slot is refused with its message, the focus on the start time and the typed values kept, and the database unchanged; the move is confirmed with "Appointment changed: …" and the row highlighted; the reason is corrected without a conflict with itself; the other patient's appointment is untouched. The doctor sees no *Change* link and receives "Access denied" with HTTP 403 at the form. Test: `test_reschedule_appointment.py`.

## 4. US-17 — Deactivate a patient

**Scenario.** A receptionist registers a patient who then has a scheduled appointment, finds the record by its number, opens *Deactivate patient*, cancels once, then confirms. The patient is checked in the search, the appointment list and the booking form, and the treating doctor opens the record in a second browser. Another doctor opens the confirmation page directly.

**Preconditions.** The saved login of the receptionist and of a doctor; the treating doctor logged in through the form in a second browser context; the appointment written to the database.

**Locators.** The search field by label and the button `Search`; the record link by its exact name (`exact=True`, so that "Deactivate …" does not also match); the confirmation text by test id `scheduled-appointments`, since its sentence changes with the count; the record number by test id `record-number`; the heading level 1 with its "Inactive" mark; the options of the `Patient` select on the booking form.

**Passes when.** The confirmation counts one scheduled appointment; *Cancel* changes nothing; confirming shows the deactivation message and the "Inactive" mark with the record number kept; the search still finds the record; the appointment stays scheduled with the patient marked inactive; the booking form no longer offers the patient; the treating doctor still opens the record; the database is checked at each step. A doctor has no Patients link and receives "Access denied" with HTTP 403 at the confirmation. Test: `test_deactivate_patient.py`.
