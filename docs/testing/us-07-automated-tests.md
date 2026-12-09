# US-07 automated tests

This document maps each acceptance criterion of US-07, record a consultation ([backlog.md](../backlog.md) §3), and each case of T-07.4 (#112) to the automated tests that verify it. All tests use synthetic accounts, patients, doctors and clinical text, never real data. The integration tests run in the `Integration tests` job of CI and the browser end-to-end tests in the `E2E` job, on every pull request. The manual checks of the clinical labels and messages (T-07.6, #114) are in [us-07-manual-checks.md](us-07-manual-checks.md).

Run them locally against the test database ([testing.md](../development/testing.md)):

```bash
pytest tests/integration/test_medical_record.py tests/integration/test_consultation_recording.py tests/integration/test_consultation_pages.py tests/integration/test_us07_consultation.py
pytest -m e2e tests/e2e/test_record_consultation.py   # browser end-to-end tests
```

## Test modules

| Module | Tests | Scope |
| --- | --- | --- |
| `tests/integration/test_medical_record.py` | 13 | the medical record model and migration `0007`: one record per appointment, the appointment's patient and doctor, required clinical fields and their limits (T-07.1, #109) |
| `tests/integration/test_consultation_recording.py` | 24 | the consultation rules without a database, and `POST /api/appointments/<id>/consultation` (T-07.2, #110) |
| `tests/integration/test_consultation_pages.py` | 14 | the consultation form, its links from the appointment list and the completion confirmation (T-07.3, #111) |
| `tests/integration/test_us07_consultation.py` | 35 | acceptance, validation, ownership and atomicity cases of T-07.4 (#112), each through the API and the form |
| `tests/e2e/test_record_consultation.py` | 2 | browser end-to-end: a doctor records a consultation from the appointment list, corrects a missing diagnosis and sees the appointment completed, the consultation cannot be recorded again, and another doctor is refused (T-07.5, #113) |

## Acceptance criteria

| US-07 acceptance criterion | Verified by |
| --- | --- |
| Given a doctor assigned to a scheduled appointment, when they submit a visit date, diagnosis and notes and complete the consultation, then the system saves the medical record and marks the appointment as "completed". | `test_us07_consultation.py::test_the_assigned_doctor_saves_the_record_and_completes_the_appointment`, `::test_the_visit_date_may_be_the_appointments_date`; the confirmation in the list: `test_consultation_pages.py::test_completing_the_form_confirms_the_completed_appointment`; in a browser: `test_record_consultation.py::test_a_doctor_records_a_consultation_and_sees_it_completed` |
| Given a receptionist, administrator or an unassigned doctor, when they attempt to record clinical information for that appointment, then the system refuses the action. | `test_us07_consultation.py::test_receptionists_and_administrators_cannot_record_clinical_information` (refused for the role), `::test_another_doctor_is_refused_and_nothing_changes`, `::test_a_doctor_account_without_a_profile_is_refused`, `::test_recording_needs_a_session`; in a browser: `test_record_consultation.py::test_another_doctor_cannot_record_the_consultation` |
| Given a saved medical record, when an authorised doctor opens the patient's history, then the consultation information is displayed. | Delivered with the patient's history of US-08: `test_medical_history.py::test_the_history_lists_every_record_of_the_patient_oldest_first` (the API, T-08.1 #116), `test_history_pages.py::test_the_history_shows_every_consultation_oldest_first_with_its_author` (the page, T-08.2 #117). |

## Cases of T-07.4

| Case | Verified by |
| --- | --- |
| Required fields | `test_us07_consultation.py::test_every_required_field_is_reported_and_nothing_is_saved`, `::test_visit_dates_outside_the_appointment_and_today_are_refused` (before the appointment, in the future, malformed), `::test_an_upcoming_appointment_cannot_be_recorded_before_its_date`, `::test_the_clinical_fields_are_limited` (200 and 4000 characters accepted, one more refused) |
| Ownership | criterion 2 above |
| Duplicate completion | `test_us07_consultation.py::test_a_second_completion_is_refused_and_the_first_record_is_kept`, `::test_two_simultaneous_completions_save_one_record` (two requests released together: HTTP 201 and 409, one record) |
| Cancelled appointments | `test_us07_consultation.py::test_a_cancelled_appointment_cannot_be_recorded` |
| Atomic persistence | `test_us07_consultation.py::test_a_failed_save_keeps_neither_the_record_nor_the_new_status` (the insert of the record fails and the status change is rolled back with it), and every refused case above checks that nothing was saved and the appointment is still scheduled |

## Mutation checks

In the browser, each of these faults made `test_record_consultation.py` fail: no consultation link in the appointment list; the appointment not completed; no confirmation; another doctor recording; the notes lost when the form reports an error; the visit date not prefilled.

Each of these faults in the application code made tests of `test_us07_consultation.py` fail: any doctor recording; the appointment not completed; cancelled appointments recordable; administrators allowed on the form; administrators allowed on the API; the record and the status saved in two transactions; no lock on the appointment and the unique conflict not handled; upcoming appointments recordable.

Removing only the lock on the appointment does not fail these tests: two simultaneous completions still save one record, because the unique appointment of the medical records table refuses the second one and the status change is rolled back with it. The lock serialises a consultation with a concurrent change of the same appointment; that case is tested with the cancellation of appointments: `test_us12_cancellation.py::test_a_cancellation_waits_for_a_consultation_in_progress_and_is_refused` (T-12.3, #95), which fails without the lock.
