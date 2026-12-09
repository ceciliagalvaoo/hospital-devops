# US-08 automated tests

This document maps each acceptance criterion of US-08, read previous medical records ([backlog.md](../backlog.md) §3), and each case of T-08.3 (#118) to the automated tests that verify it. All tests use synthetic accounts, patients, doctors and clinical text, never real data. They run in the `Tests` job of CI on every pull request. The end-to-end test (T-08.4, #119) is added with its task. No manual test cases are defined for US-08: the history is read-only, and its ordering and access are automated.

Run them locally against the test database ([testing.md](../development/testing.md)):

```bash
pytest tests/integration/test_medical_history.py tests/integration/test_history_pages.py tests/integration/test_us08_medical_history.py
```

## Test modules

| Module | Tests | Scope |
| --- | --- | --- |
| `tests/integration/test_medical_history.py` | 15 | the history retrieval and `GET /api/patients/<id>/medical-history` (T-08.1, #116) |
| `tests/integration/test_history_pages.py` | 11 | the history page, its link from the patient's record and its empty state (T-08.2, #117) |
| `tests/integration/test_us08_medical_history.py` | 26 | acceptance, ordering and access cases of T-08.3 (#118), each through the API and the page |

## Acceptance criteria

| US-08 acceptance criterion | Verified by |
| --- | --- |
| Given a doctor authorised for a patient, when they open the patient's medical history, then previous records are displayed in chronological order. | `test_us08_medical_history.py::test_an_authorised_doctor_reads_every_record_in_chronological_order` (five records by two doctors, inserted out of order, two on the same visit date), `::test_a_doctor_related_by_a_completed_appointment_reads_the_history`, `::test_a_consultation_recorded_through_the_application_appears_in_the_history`, `::test_only_the_patients_own_records_are_listed` |
| Given an authorised patient without medical records, when the history is opened, then an empty-state message is displayed. | `test_us08_medical_history.py::test_an_authorised_patient_without_records_has_an_empty_history`; the message on the page: `test_history_pages.py::test_a_patient_without_records_shows_the_empty_state` |
| Given a receptionist, administrator or unrelated doctor, when they request the medical history, then the system refuses the action. | `test_us08_medical_history.py::test_receptionists_and_administrators_are_refused`, `::test_doctors_without_a_relationship_are_refused` (unrelated, only a cancelled appointment, no doctor profile, unknown patient), `::test_cancelling_the_only_appointment_ends_the_access`, `::test_the_history_needs_a_session`; every refusal checks that no clinical text is returned |

## Cases of T-08.3

| Case | Verified by |
| --- | --- |
| Ordering | criterion 1 above: from the oldest visit to the most recent, and records of the same visit date in the order they were saved, which differs from the order they were inserted |
| Empty histories | criterion 2 above |
| Denial for receptionists, administrators and unrelated doctors | criterion 3 above |

## Product Owner decisions

The decisions of 2026-12-09 for US-08 are each tested: a doctor reads every record of the patient, also those written by other doctors (`::test_an_authorised_doctor_reads_every_record_in_chronological_order`), and the history runs from the oldest visit to the most recent (the same test). Access follows the rule of US-06: a scheduled or completed appointment relates a doctor to a patient, a cancelled one does not.

## Mutation checks

Each of these faults in the application code made tests of `test_us08_medical_history.py` fail: newest first; records of the same visit date by insertion order instead of the time saved; the page reversing the order; only the doctor's own records; no relationship check; cancelled appointments relating; completed appointments not relating; administrators allowed on the API; receptionists allowed on the page; doctor accounts without a profile passing.

The fault of the same-day order first survived, because the record saved first was also inserted first; the test data now inserts them in the opposite order.
