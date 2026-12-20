# US-11 automated tests

This document maps each acceptance criterion of US-11, update an appointment ([backlog.md](../backlog.md) §3), and each case of its test tasks to the automated tests that verify them. All tests use synthetic accounts, doctors and patients, never real data, and a fixed hospital clock. The integration tests run in the `Integration tests` job of CI on every pull request; the browser end-to-end tests (T-11.4, #91) run with `pytest -m e2e` in the `E2E` job, against the container of the image built for the commit.

Run them locally against the test database ([testing.md](../development/testing.md)):

```bash
pytest tests/integration/test_appointment_update.py tests/integration/test_appointment_edit_pages.py tests/integration/test_us11_appointment_update.py
pytest -m e2e tests/e2e/test_reschedule_appointment.py   # browser end-to-end tests
```

## Test modules

| Module | Tests | Scope |
| --- | --- | --- |
| `tests/integration/test_appointment_update.py` | 17 functions (27 cases) | the update rule of `app/appointments.py` and `POST /api/appointments/<id>` (T-11.1, #88): the new slot and reason saved with the same patient, the unchanged slot, invalid fields, inactive patient and doctor, completed and cancelled appointments, the database's refusal of a slot taken at the same moment, the lock released after a refused change, both allowed roles, doctors and no session |
| `tests/integration/test_appointment_edit_pages.py` | 14 functions (16 cases) | the edit form and the "Change" action of the list (T-11.2, #89): the form filled in as the appointment is, saving with the confirmation, the refusals explained, completed and cancelled appointments, unknown appointments, doctors and no session |
| `tests/integration/test_us11_appointment_update.py` | 55 cases | the acceptance and access tests of T-11.3 (#90): every change through the API and the edit form, by a receptionist and an administrator |
| `tests/e2e/test_reschedule_appointment.py` | 2 | browser end-to-end: a receptionist books two patients, opens the form of the first from the list, is refused the slot of the second with the reason and what was typed kept, moves the appointment to a free slot, then corrects its reason without moving it; the doctor of the appointment sees no "Change" and gets "Access denied" at the form (T-11.4, #91) |
| `tests/integration/test_us01_authentication.py` | (shared) | both update routes refuse requests without a CSRF token |

## Acceptance criteria

| US-11 acceptance criterion | Verified by |
| --- | --- |
| Given a scheduled appointment and a new slot within the doctor's availability without a conflict, when a receptionist or administrator saves the change, then the appointment is updated. | `test_us11_appointment_update.py::test_a_new_free_slot_within_the_availability_is_saved` (both roles, API and form: another doctor, date, time and reason saved on the same appointment, for the same patient, still scheduled), `::test_the_old_slot_is_released_and_can_be_booked`, `::test_moving_within_the_same_day_and_doctor_is_not_a_conflict_with_itself`; in a browser: `test_reschedule_appointment.py::test_reschedule_an_appointment_and_refuse_a_conflicting_slot` (the confirmation "Appointment changed" and the row highlighted) |
| Given a conflicting slot, a slot outside the doctor's availability, or an inactive patient or doctor, when the change is submitted, then the system rejects it and explains the reason. | `::test_a_conflicting_or_unavailable_slot_is_refused_with_the_reason` (both roles, API and form, HTTP 422 with exactly the message of the field and nothing changed: a slot held by another appointment, after the doctor's hours, on a weekday the doctor does not work, a past date), `::test_moving_to_another_doctors_booked_slot_is_refused`, `::test_an_inactive_patient_or_doctor_is_refused_with_the_reason` (both roles), `::test_moving_to_an_inactive_doctor_is_refused`, `::test_a_completed_or_cancelled_appointment_cannot_be_changed` (HTTP 409); in a browser: the conflict refused with its message, the focus on the start time and what was typed kept |
| Given an appointment saved without changing its slot, when the update is processed, then the appointment is not treated as conflicting with itself. | `::test_saving_without_changing_the_slot_does_not_conflict_with_itself` (both roles, API and form), `::test_an_unchanged_slot_is_kept_after_the_doctor_stopped_working_then` (the slot is kept, a move to a time outside the new availability is refused); in a browser: the reason corrected without moving the appointment |
| Given an authenticated doctor, when they attempt to update an appointment, then the system refuses the action. | `::test_doctors_are_refused` (API and form, HTTP 403, for the doctor of the appointment and another doctor; nothing changes), `::test_doctors_cannot_open_the_edit_form`; in a browser: `test_reschedule_appointment.py::test_doctors_cannot_change_appointments` (no "Change" in the doctor's list, "Access denied" at the form, nothing changed) |

## Cases of T-11.3

| Case | Verified by |
| --- | --- |
| Conflicts | criterion 2 above: a slot held by another scheduled appointment of the same doctor, and of the new doctor |
| Unchanged slots | criterion 3 above |
| Inactive entities | criterion 2 above: the patient, the current doctor and a new doctor |
| Denied doctor access | criterion 4 above; without a valid session ([requirements.md](../requirements.md) §2.4): `::test_a_change_without_a_session_is_refused` (API HTTP 401, form HTTP 401 with the login page), `::test_a_deactivated_receptionist_can_no_longer_change` |

## Mutation checks

Each of these faults in the application code made tests of `test_us11_appointment_update.py` fail: an unchanged slot checked again; a moved time treated as unchanged; every update treated as unchanged; inactive patients and doctors accepted; completed appointments changed; doctors allowed on the API; doctors allowed on the form.

Removing only the conflict check of the rules left every test passing, because the partial unique index of the appointments table then refuses the slot and the update reports it with the same message. That is the database's final guard working on its own (#88). Removing the rule and the translation of the index error together made six tests fail.

The end-to-end test fails when an unchanged slot is checked again, when a refused change loses what was typed, when the changed row is not highlighted, when the new time is not saved, when doctors see "Change" and when doctors may open the form. It still passes without the conflict check of the rules, for the reason above: the database refuses the slot with the same message.
