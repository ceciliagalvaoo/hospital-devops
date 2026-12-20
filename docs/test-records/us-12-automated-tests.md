# US-12 automated tests

This document maps each acceptance criterion of US-12, cancel an appointment ([backlog.md](../backlog.md) §3), and each case of T-12.3 (#95) to the automated tests that verify it. All tests use synthetic accounts, patients and doctors, never real data. The integration tests run in the `Integration tests` job of CI and the browser end-to-end tests in the `E2E` job, on every pull request. No manual test cases are defined for US-12 ([test-plan.md](../test-plan.md)): cancelling is a single confirmed action, and its confirmation, refusals and status display are automated.

Run them locally against the test database ([testing.md](../development/testing.md)):

```bash
pytest tests/integration/test_appointment_cancellation.py tests/integration/test_cancellation_pages.py tests/integration/test_us12_cancellation.py
pytest -m e2e tests/e2e/test_cancel_and_rebook.py   # browser end-to-end tests
```

## Test modules

| Module | Tests | Scope |
| --- | --- | --- |
| `tests/integration/test_appointment_cancellation.py` | 18 | the cancellation rule, `POST /api/appointments/<id>/cancel` and migration `0008` (T-12.1, #93) |
| `tests/integration/test_cancellation_pages.py` | 15 | the cancellation link, the confirmation page and the cancelled status in the list (T-12.2, #94) |
| `tests/integration/test_us12_cancellation.py` | 20 | acceptance, slot release, status transition and access cases of T-12.3 (#95), each through the API and the pages, and two concurrency tests against the committed database |
| `tests/e2e/test_cancel_and_rebook.py` | 2 | browser end-to-end: a receptionist sees the slot taken, keeps and then cancels an appointment after its confirmation, sees it kept with who cancelled it, and books another patient in the released slot; a doctor with a scheduled appointment has no cancel link and is refused (T-12.4, #96) |

## Acceptance criteria

| US-12 acceptance criterion | Verified by |
| --- | --- |
| Given a scheduled appointment, when a receptionist or administrator cancels it, then its status becomes "cancelled" and the record is retained. | `test_us12_cancellation.py::test_staff_cancel_a_scheduled_appointment_and_its_record_is_retained` (with who cancelled it and when), `::test_a_past_appointment_without_a_consultation_can_be_cancelled`; the display: `test_cancellation_pages.py::test_confirming_cancels_and_returns_to_the_list_with_a_confirmation`; in a browser: `test_cancel_and_rebook.py::test_cancel_an_appointment_and_book_the_released_slot` |
| Given a cancelled appointment, when a new booking is submitted for the same doctor and slot, then the booking can be accepted. | `test_us12_cancellation.py::test_the_slot_of_a_cancelled_appointment_can_be_booked_again` (refused before the cancellation, accepted after it, the cancelled appointment kept); in a browser: `test_cancel_and_rebook.py::test_cancel_an_appointment_and_book_the_released_slot` |
| Given a completed or already cancelled appointment, when cancellation is attempted, then the system rejects the status change. | `test_us12_cancellation.py::test_completed_and_cancelled_appointments_cannot_be_cancelled`, `::test_a_cancelled_appointment_cannot_be_completed_afterwards`, `::test_a_cancellation_waits_for_a_consultation_in_progress_and_is_refused`, `::test_two_simultaneous_cancellations_cancel_once` |
| Given an authenticated doctor, when they attempt to cancel an appointment, then the system refuses the action. | `test_us12_cancellation.py::test_a_doctor_cannot_cancel_even_their_own_appointment` (HTTP 403 on the API, the page and the confirmation, and no link in the list), `::test_cancelling_needs_a_session`; in a browser: `test_cancel_and_rebook.py::test_doctors_cannot_cancel_appointments` |

## Cases of T-12.3

| Case | Verified by |
| --- | --- |
| Retained history | criterion 1 above |
| Slot release | criterion 2 above |
| Invalid status transitions | criterion 3 above, also when a consultation and a cancellation of the same appointment, or two cancellations, arrive at the same time |
| Denied doctor access | criterion 4 above |

## Product Owner decisions

The decisions of 2026-12-09 for US-12 are each tested: any scheduled appointment can be cancelled, also a past one without a consultation (`::test_a_past_appointment_without_a_consultation_can_be_cancelled`), and the hospital keeps who cancelled it and when (`::test_staff_cancel_a_scheduled_appointment_and_its_record_is_retained`).

## Mutation checks

In the browser, each of these faults made `test_cancel_and_rebook.py` fail: cancelled appointments still holding their slot; no cancel link; keeping the appointment leaving the list; who cancelled not shown; the appointment not cancelled; doctors seeing the cancel link. The last one first survived, because the doctor of the test had no appointments; the test now uses a doctor with a scheduled appointment.

Each of these faults in the application code made tests of `test_us12_cancellation.py` fail: the cancellation not committed; no lock on the appointment when recording a consultation; the cancellation without its status condition; completed appointments cancellable; doctors allowed on the API; doctors allowed on the page; who cancelled not stored; cancelled appointments still holding their slot.

The first two faults did not fail the tests of their own tasks (#93 and #112), which share one database session or do not change the appointment concurrently; the concurrency tests here run against the committed database and catch both.
