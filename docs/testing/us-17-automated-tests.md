# US-17 automated tests

This document maps each acceptance criterion of US-17, deactivate a patient ([backlog.md](../backlog.md) §3), and each case of its test tasks to the automated tests that verify them. All tests use synthetic accounts, doctors and patients, never real data. The integration tests run in the `Integration tests` job of CI on every pull request.

Run them locally against the test database ([testing.md](../development/testing.md)):

```bash
pytest tests/integration/test_patient_deactivation.py tests/integration/test_patient_pages.py tests/integration/test_us17_patient_deactivation.py
```

## Test modules

| Module | Tests | Scope |
| --- | --- | --- |
| `tests/integration/test_patient_deactivation.py` | 6 | `POST /api/patients/<id>/deactivate`: deactivation by both allowed roles with everything else kept, twice, an unknown patient, doctors, no session (T-17.1, #48) |
| `tests/integration/test_patient_pages.py` | 9, and 2 cases of the access test | the link to the confirmation, the explanation and the count of scheduled appointments, confirming, the "Inactive" indicator in the record, the search, the appointment lists and the doctor's record, unknown patients (T-17.2, #49) |
| `tests/integration/test_us17_patient_deactivation.py` | 25 | deactivation, retention of the patient's data and denied doctor access of T-17.3 (#50), each deactivation through the API and the confirmation page |
| `tests/integration/test_us01_authentication.py` | (shared) | both deactivation routes refuse requests without a CSRF token |

## Acceptance criteria

| US-17 acceptance criterion | Verified by |
| --- | --- |
| Given an active patient, when a receptionist or administrator deactivates the patient, then the patient record, historical appointments and medical records are retained and new bookings are refused. | Deactivation and the record: `test_us17_patient_deactivation.py::test_receptionists_and_administrators_deactivate_and_the_record_is_retained` (both roles, API and page; only the status changes: record number, name, date of birth and contacts are kept), `::test_the_retained_record_is_still_found_and_opened` (opened through the API, found by the search, shown with its details and "Inactive"), `::test_other_patients_stay_active`, `::test_deactivating_an_inactive_patient_changes_nothing`, `::test_editing_the_contacts_of_an_inactive_patient_keeps_it_inactive`, `::test_an_unknown_patient_is_not_found` (HTTP 404). Historical appointments, medical records and refused bookings: T-17.4 (#51). |
| Given an authenticated doctor, when they attempt to deactivate a patient, then the system refuses the action. | `test_us17_patient_deactivation.py::test_doctors_are_refused` (API and page, HTTP 403, both a doctor without an appointment with the patient and the treating doctor, who may open the record; the patient stays active), `::test_doctors_cannot_open_the_confirmation` (HTTP 403, nothing of the patient shown); `test_patient_pages.py::test_doctors_cannot_open_the_patient_pages` |

## Cases of T-17.3

| Case | Verified by |
| --- | --- |
| Deactivation | criterion 1 above, through the API and the confirmation page, by receptionists and administrators, including a repeated deactivation and an unknown patient |
| Retention of patient data | criterion 1 above: `::test_receptionists_and_administrators_deactivate_and_the_record_is_retained`, `::test_the_retained_record_is_still_found_and_opened`, `::test_editing_the_contacts_of_an_inactive_patient_keeps_it_inactive` |
| Denied doctor access | criterion 2 above; without a valid session ([requirements.md](../requirements.md) §2.4): `::test_deactivation_without_a_session_is_refused` (API HTTP 401, page HTTP 401 with the login page), `::test_the_confirmation_without_a_session_shows_the_login_page`, `::test_a_deactivated_receptionist_can_no_longer_deactivate` |

## Mutation checks

Each of these faults in the application code made tests of `test_us17_patient_deactivation.py` fail: the confirmation page deactivating nothing; the e-mail cleared on deactivation; every patient deactivated instead of one; a contact edit that reactivates the patient; doctors allowed on the API; doctors allowed on the page; doctors allowed to open the confirmation; administrators refused on the API.
