# US-17 automated tests

This document maps each acceptance criterion of US-17, deactivate a patient ([backlog.md](../backlog.md) §3), and each case of its test tasks to the automated tests that verify them. All tests use synthetic accounts, doctors and patients, never real data. The integration tests run in the `Integration tests` job of CI on every pull request; the browser end-to-end tests (T-17.5, #52) run with `pytest -m e2e` in the `E2E` job, against the container of the image built for the commit.

Run them locally against the test database ([testing.md](../development/testing.md)):

```bash
pytest tests/integration/test_patient_deactivation.py tests/integration/test_patient_pages.py tests/integration/test_us17_patient_deactivation.py tests/integration/test_us17_history_and_bookings.py
pytest -m e2e tests/e2e/test_deactivate_patient.py   # browser end-to-end tests
```

## Test modules

| Module | Tests | Scope |
| --- | --- | --- |
| `tests/integration/test_patient_deactivation.py` | 6 | `POST /api/patients/<id>/deactivate`: deactivation by both allowed roles with everything else kept, twice, an unknown patient, doctors, no session (T-17.1, #48) |
| `tests/integration/test_patient_pages.py` | 9, and 2 cases of the access test | the link to the confirmation, the explanation and the count of scheduled appointments, confirming, the "Inactive" indicator in the record, the search, the appointment lists and the doctor's record, unknown patients (T-17.2, #49) |
| `tests/integration/test_us17_patient_deactivation.py` | 25 | deactivation, retention of the patient's data and denied doctor access of T-17.3 (#50), each deactivation through the API and the confirmation page |
| `tests/integration/test_us17_history_and_bookings.py` | 22 | historical appointments and medical records retained and new bookings refused, T-17.4 (#51): after a deactivation through the API and the confirmation page; bookings through the API and the booking form, by a receptionist and an administrator; the hospital clock fixed |
| `tests/e2e/test_deactivate_patient.py` | 2 | browser end-to-end: a receptionist registers a patient who has a scheduled appointment, finds the record, cancels once and deactivates it; the search, the appointment list and the doctor's view of the record mark the patient inactive, the appointment stays scheduled and the booking form no longer offers the patient; doctors cannot deactivate (T-17.5, #52) |
| `tests/integration/test_us01_authentication.py` | (shared) | both deactivation routes refuse requests without a CSRF token |

## Acceptance criteria

| US-17 acceptance criterion | Verified by |
| --- | --- |
| Given an active patient, when a receptionist or administrator deactivates the patient, then the patient record, historical appointments and medical records are retained and new bookings are refused. | Deactivation and the record: `test_us17_patient_deactivation.py::test_receptionists_and_administrators_deactivate_and_the_record_is_retained` (both roles, API and page; only the status changes: record number, name, date of birth and contacts are kept), `::test_the_retained_record_is_still_found_and_opened` (opened through the API, found by the search, shown with its details and "Inactive"), `::test_other_patients_stay_active`, `::test_deactivating_an_inactive_patient_changes_nothing`, `::test_editing_the_contacts_of_an_inactive_patient_keeps_it_inactive`, `::test_an_unknown_patient_is_not_found` (HTTP 404). Historical appointments and medical records: `test_us17_history_and_bookings.py::test_every_appointment_and_medical_record_of_the_patient_is_retained` (two completed appointments with their records by two doctors, a cancelled one, one scheduled today and one next week, compared before and after: nothing cancelled or deleted), `::test_the_treating_doctors_still_read_the_record_and_the_whole_history` (both doctors, through the API and the page, the records of both), `::test_the_doctor_can_still_complete_a_booked_appointment`, `::test_the_reception_still_sees_and_can_cancel_the_patients_appointments` (API and list, marked "Inactive"). New bookings refused: `::test_a_new_booking_for_the_inactive_patient_is_refused` (the same request accepted while the patient is active; afterwards HTTP 422 with "Choose an active patient." at the patient and nothing saved, through the API and the form, for receptionists and administrators), `::test_a_slot_released_by_a_cancellation_cannot_be_rebooked_for_the_inactive_patient`, `::test_other_patients_can_still_be_booked`, `::test_the_booking_form_no_longer_offers_the_inactive_patient`. In a browser: `test_deactivate_patient.py::test_deactivate_a_patient_and_new_bookings_are_refused` (the confirmation counts the scheduled appointment, Cancel changes nothing, confirming marks the record "Inactive" with its number kept; the search still finds it, the appointment stays scheduled with the patient marked inactive, the treating doctor still opens the record, and the booking form no longer offers the patient). |
| Given an authenticated doctor, when they attempt to deactivate a patient, then the system refuses the action. | `test_us17_patient_deactivation.py::test_doctors_are_refused` (API and page, HTTP 403, both a doctor without an appointment with the patient and the treating doctor, who may open the record; the patient stays active), `::test_doctors_cannot_open_the_confirmation` (HTTP 403, nothing of the patient shown); `test_patient_pages.py::test_doctors_cannot_open_the_patient_pages`; in a browser: `test_deactivate_patient.py::test_doctors_cannot_deactivate_patients` (no Patients link, HTTP 403 "Access denied" at the confirmation, no button, the patient stays active) |

## Cases of T-17.3

| Case | Verified by |
| --- | --- |
| Deactivation | criterion 1 above, through the API and the confirmation page, by receptionists and administrators, including a repeated deactivation and an unknown patient |
| Retention of patient data | criterion 1 above: `::test_receptionists_and_administrators_deactivate_and_the_record_is_retained`, `::test_the_retained_record_is_still_found_and_opened`, `::test_editing_the_contacts_of_an_inactive_patient_keeps_it_inactive` |
| Denied doctor access | criterion 2 above; without a valid session ([requirements.md](../requirements.md) §2.4): `::test_deactivation_without_a_session_is_refused` (API HTTP 401, page HTTP 401 with the login page), `::test_the_confirmation_without_a_session_shows_the_login_page`, `::test_a_deactivated_receptionist_can_no_longer_deactivate` |

## Cases of T-17.4

| Case | Verified by |
| --- | --- |
| Historical appointments and medical records remain | criterion 1 above: `test_us17_history_and_bookings.py::test_every_appointment_and_medical_record_of_the_patient_is_retained` and the three tests after it, through which the treating doctors and the reception still use the history |
| New bookings are refused | criterion 1 above: `::test_a_new_booking_for_the_inactive_patient_is_refused` and the three tests after it |

## Mutation checks

Each of these faults in the application code made tests of `test_us17_patient_deactivation.py` fail: the confirmation page deactivating nothing; the e-mail cleared on deactivation; every patient deactivated instead of one; a contact edit that reactivates the patient; doctors allowed on the API; doctors allowed on the page; doctors allowed to open the confirmation; administrators refused on the API.

Each of these faults made tests of `test_us17_history_and_bookings.py` fail: booking that ignores the patient's status; a booking form that offers every patient; a deactivation that cancels the scheduled appointments; a deactivation that deletes the medical records; the medical history of an inactive patient refused to the treating doctors; doctors no longer allowed to open an inactive patient's record.

The end-to-end test fails when confirming deactivates nothing, when the booking form offers every patient, when deactivation cancels the patient's appointments, when the appointment list has no "Inactive" indicator for the patient, when the treating doctor can no longer open an inactive patient's record and when doctors may open the confirmation.
