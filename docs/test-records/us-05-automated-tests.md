# US-05 automated tests

This document maps each acceptance criterion of US-05, view my appointments ([backlog.md](../backlog.md) §3), and each case of T-05.3 (#85) to the automated tests that verify it. All tests use synthetic accounts, patients and doctors, never real data. The unit and integration tests run in the `Unit tests` and `Integration tests` jobs of CI on every pull request; the browser end-to-end tests (T-05.4, #86) run with `pytest -m e2e` in the `E2E` job.

Run them locally against the test database ([testing.md](../development/testing.md)):

```bash
pytest tests/integration/test_doctor_appointments.py tests/integration/test_appointment_pages.py tests/integration/test_us05_doctor_appointments.py
pytest -m e2e tests/e2e/test_two_doctors_see_separate_lists.py   # browser end-to-end tests
```

## Test modules

| Module | Tests | Scope |
| --- | --- | --- |
| `tests/integration/test_doctor_appointments.py` | 8 | the scoped queries and `GET /api/appointments`, `GET /api/appointments/<id>` (T-05.1, #83) |
| `tests/integration/test_appointment_pages.py` | 5 of 17 | the appointment list of the appointments area for doctors and staff (T-05.2, #84) |
| `tests/integration/test_us05_doctor_appointments.py` | 21 | acceptance and access cases of T-05.3 (#85), each list through the API and the page |
| `tests/e2e/test_two_doctors_see_separate_lists.py` | 2 | browser end-to-end: two doctors log in one after the other and see separate lists; a direct request for another doctor's appointment refused (T-05.4, #86) |

## Acceptance criteria

| US-05 acceptance criterion | Verified by |
| --- | --- |
| Given an authenticated doctor, when they open their appointment list, then only appointments assigned to them are shown with their date, time and status. | `test_us05_doctor_appointments.py::test_a_doctor_sees_only_their_appointments_with_date_time_and_status` (API and page: the three appointments of the doctor, by date and time, with scheduled, completed and cancelled), `::test_each_doctor_has_a_separate_list`, `::test_a_doctor_account_without_a_profile_sees_no_appointment`; `test_appointment_pages.py::test_a_doctor_sees_only_their_own_appointments_with_date_time_and_status` (the table, without the doctor column); in a browser: `test_two_doctors_see_separate_lists.py::test_two_doctors_see_only_their_own_appointments` (each doctor, from the navigation, sees only their patients with the date, the slot and the status, and no booking link) |
| Given a doctor, when they request another doctor's appointment, including through a direct request, then the system refuses the action. | `test_us05_doctor_appointments.py::test_a_doctor_is_refused_every_appointment_of_another_doctor` (HTTP 403 for each of them by its id, HTTP 200 for the doctor's own), `::test_a_doctor_without_a_profile_is_refused_every_appointment`, `::test_query_parameters_cannot_widen_a_doctors_list` (`?doctor_id=` of another doctor, API and page); `test_doctor_appointments.py::test_a_doctor_reads_an_own_appointment_but_not_another_doctors`; in a browser: `test_two_doctors_see_separate_lists.py::test_a_direct_request_for_another_doctors_appointment_is_refused` (the logged-in browser requests the other doctor's appointment by its id: HTTP 403) |

## Cases of T-05.3

| Case | Verified by |
| --- | --- |
| Doctor scoping | criterion 1 above; staff, which the RBAC matrix allows to see every appointment: `test_us05_doctor_appointments.py::test_receptionists_and_administrators_see_every_appointment`, `::test_staff_may_read_any_appointment` |
| Attempts to access another doctor's appointments | criterion 2 above; without a valid session ([requirements.md](../requirements.md) §2.4): `test_us05_doctor_appointments.py::test_appointments_need_a_session` (HTTP 401 for the list, the page and one appointment), `::test_a_deactivated_doctor_can_no_longer_read_appointments` |

## Mutation checks

Each of these faults in the application code made tests of `test_us05_doctor_appointments.py` fail: the page listing every appointment for doctors; the API honouring a `doctor_id` parameter; a direct request not checked against the doctor; a doctor without a profile allowed every appointment; cancelled appointments hidden from the doctor; staff limited to scheduled appointments.

The end-to-end tests fail when the page lists every appointment for doctors, when a direct request is not checked against the doctor, when the status is not shown, when the explanation for doctors is removed and when doctors are offered the booking link.
