# US-06 automated tests

This document maps each acceptance criterion of US-06, open a patient's record ([backlog.md](../backlog.md) §3), and each case of T-06.3 (#106) to the automated tests that verify it. All tests use synthetic accounts, patients and doctors, never real data. They run in the `Tests` job of CI on every pull request. The end-to-end test (T-06.4, #107) is added to this map with its task.

Run them locally against the test database ([testing.md](../development/testing.md)):

```bash
pytest tests/integration/test_patient_record_access.py tests/integration/test_record_pages.py tests/integration/test_us06_patient_record.py
```

## Test modules

| Module | Tests | Scope |
| --- | --- | --- |
| `tests/integration/test_patient_record_access.py` | 12 | the doctor-patient relationship and `GET /api/patients/<id>` (T-06.1, #104) |
| `tests/integration/test_record_pages.py` | 9 | the doctor's record view and the links from the appointment list (T-06.2, #105) |
| `tests/integration/test_us06_patient_record.py` | 20 | acceptance and authorisation cases of T-06.3 (#106), each through the API and the page |

## Acceptance criteria

| US-06 acceptance criterion | Verified by |
| --- | --- |
| Given a doctor with an appointment for a patient, when they open that patient's record from the appointment, then the patient's details are displayed. | `test_us06_patient_record.py::test_a_doctor_with_an_appointment_opens_the_patients_record` (scheduled and completed appointments, API and page), `::test_the_record_is_opened_from_the_appointment_list` (the link in the list, then the page); `test_record_pages.py::test_a_doctor_opens_the_record_with_their_appointments_with_the_patient` |
| Given a doctor without an appointment relationship to a patient, when they request that patient's record, including with an altered identifier, then the system refuses the action. | `test_us06_patient_record.py::test_a_patient_of_another_doctor_is_refused`, `::test_a_cancelled_appointment_gives_no_access` (Product Owner decision of 2026-12-02), `::test_cancelling_the_last_appointment_ends_the_access`, `::test_altered_identifiers_are_refused_like_unrelated_patients` (three other patients and a missing id: all HTTP 403, with the same answer for an existing and a missing record), `::test_a_doctor_account_without_a_profile_opens_no_record`; API and page |

## Cases of T-06.3

| Case | Verified by |
| --- | --- |
| Authorised access | criterion 1 above |
| Unrelated patients | criterion 2 above |
| Direct requests with altered identifiers | `test_us06_patient_record.py::test_altered_identifiers_are_refused_like_unrelated_patients`; other roles and sessions ([requirements.md](../requirements.md) §2.4): `::test_staff_open_records_through_the_api_but_not_the_doctors_view`, `::test_records_need_a_session` (HTTP 401), `::test_a_deactivated_doctor_can_no_longer_open_records` |

## Mutation checks

Each of these faults in the application code made tests of `test_us06_patient_record.py` fail: an appointment of any doctor relating; cancelled appointments relating; unknown ids answered with HTTP 404 to doctors, which would reveal which records exist; the page skipping the relationship; the API skipping the relationship; a doctor without a profile opening every record.
