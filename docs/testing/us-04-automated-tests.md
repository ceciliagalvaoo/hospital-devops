# US-04 automated tests

This document maps each acceptance criterion of US-04, schedule an appointment ([backlog.md](../backlog.md) §3), and each case of T-04.5 (#78) to the automated tests that verify it. All tests use synthetic accounts, patients and doctors, never real data. They run in the `Tests` job of CI on every pull request. The booking page (T-04.4, #77), the end-to-end test (T-04.6, #79) and the manual checks (T-04.7, #80) are added to this map with their tasks.

Run them locally against the test database ([testing.md](../development/testing.md)):

```bash
pytest tests/test_booking_validator.py tests/integration/test_appointment.py tests/integration/test_booking_rules.py tests/integration/test_appointment_booking.py tests/integration/test_us04_appointment_booking.py
```

## Test modules

| Module | Tests | Scope |
| --- | --- | --- |
| `tests/integration/test_appointment.py` | 14 | appointment model and migration: the partial unique index of a scheduled slot, the half-hour start, the status (T-04.1, #74) |
| `tests/integration/test_booking_rules.py` | 34 | booking rules against the database: active patient and doctor, fields, past slots, availability, conflicts (T-04.2, #75) |
| `tests/test_booking_validator.py` | 35 | unit tests of the slot rules without a database: availability boundaries, past slots, conflicting slots, cancelled and completed appointments (T-04.8, #81) |
| `tests/integration/test_appointment_booking.py` | 12 | `POST /api/appointments`, the transaction and its rollback after a lost race, the hospital clock (T-04.3, #76) |
| `tests/integration/test_us04_appointment_booking.py` | 23 | acceptance, concurrency and access cases of T-04.5 (#78) |
| `tests/integration/test_us01_authentication.py` | (shared) | the booking route refuses requests without a CSRF token |

## Acceptance criteria

| US-04 acceptance criterion | Verified by |
| --- | --- |
| Given an active patient, an active doctor and an available slot, when a receptionist submits all required appointment details, then the system creates an appointment with status "scheduled". | `test_us04_appointment_booking.py::test_a_valid_booking_creates_a_scheduled_appointment` (a receptionist and an administrator; the database holds the patient, the doctor, the slot and the status), `::test_the_first_and_last_slots_of_each_range_can_be_booked`; `test_appointment_booking.py::test_receptionists_and_administrators_book_a_scheduled_appointment` (the response) |
| Given a doctor already has a scheduled appointment at a particular date and time, when another booking is attempted for that same doctor and slot, then the system rejects it and explains the conflict. | `test_us04_appointment_booking.py::test_a_second_booking_of_the_same_doctor_and_slot_is_refused_and_explained` (HTTP 422 with "The doctor already has an appointment at this date and time. Choose another time.", nothing saved), `::test_two_concurrent_bookings_of_one_slot_create_one_appointment` (two real requests that both see the slot free: one HTTP 201, one HTTP 422 with the same message, one appointment stored), `::test_the_same_slot_is_free_for_another_doctor_and_the_next_slot_is_free`, `::test_a_slot_released_by_a_cancelled_or_completed_appointment_can_be_booked`; `test_appointment.py::test_a_scheduled_slot_cannot_be_booked_twice_for_the_same_doctor` (the database index) |
| Given an inactive patient, an inactive doctor or a slot outside the doctor's availability, when booking is attempted, then the system rejects the appointment. | `test_us04_appointment_booking.py::test_an_inactive_patient_is_refused`, `::test_an_inactive_doctor_is_refused`, `::test_a_slot_outside_the_availability_is_refused` (before the morning, where the morning ends, lunch, after the day, a weekday without ranges), `::test_a_past_slot_is_refused`; HTTP 422, nothing saved; `test_booking_validator.py` (the boundaries to the minute) |

## Cases of T-04.5

| Case | Verified by |
| --- | --- |
| Inactive entities | criterion 3 above |
| Availability boundaries | criterion 3 above; the first and last slot of each range accepted (criterion 1); `test_booking_validator.py` |
| Duplicate and concurrent bookings | criterion 2 above. The concurrency test commits its data, sends two requests at the same time with their own database sessions, and holds both after they read the slot as free, so the database index decides; it passed five runs in a row |
| Denied doctor access | `test_us04_appointment_booking.py::test_doctors_cannot_book_even_their_own_appointments` (HTTP 403); without a valid session ([requirements.md](../requirements.md) §2.4): `::test_booking_without_a_session_is_refused`, `::test_a_deactivated_receptionist_can_no_longer_book` (HTTP 401) |

US-13 (`docs/sprints/sprint-3.md` §1.5): `test_us04_appointment_booking.py::test_a_doctor_update_keeps_the_doctors_existing_appointments` checks that a doctor update removing the availability of a booked slot keeps the appointment scheduled, while new bookings follow the new availability.

## Mutation checks

Each of these faults made tests of `test_us04_appointment_booking.py` fail: no slot index in the database (only the concurrency test fails, because the rules still refuse a sequential duplicate); the lost race not caught; inactive patients accepted; no availability check; doctors allowed to book; a doctor update cancelling the doctor's appointments.
