# US-16 automated tests

This document maps each acceptance criterion of US-16, deactivate a doctor ([backlog.md](../backlog.md) §3), and each case of its test tasks to the automated tests that verify them. All tests use synthetic accounts, doctors and patients, never real data. The integration tests run in the `Integration tests` job of CI on every pull request; the browser end-to-end tests (T-16.5, #71) run with `pytest -m e2e` in the `E2E` job, against the container of the image built for the commit.

Run them locally against the test database ([testing.md](../development/testing.md)):

```bash
pytest tests/integration/test_doctor_deactivation.py tests/integration/test_doctor_pages.py tests/integration/test_us16_doctor_deactivation.py tests/integration/test_us16_history_and_bookings.py
pytest -m e2e tests/e2e/test_deactivate_doctor.py   # browser end-to-end tests
```

## Test modules

| Module | Tests | Scope |
| --- | --- | --- |
| `tests/integration/test_doctor_deactivation.py` | 6 | `POST /api/doctors/<id>/deactivate`: deactivation with everything else kept, twice, an unknown doctor, other roles, no session (T-16.1, #67) |
| `tests/integration/test_doctor_pages.py` | 8 of 46, and 4 cases of the access test | the links to the confirmation, the explanation and the count of scheduled appointments, confirming, the "Inactive" indicator in the profile, the doctors list and the appointment list, unknown doctors (T-16.2, #68); both routes in the access test of the doctor pages |
| `tests/integration/test_us16_doctor_deactivation.py` | 24 | deactivation, profile retention and denied access of T-16.3 (#69), each deactivation through the API and the confirmation page |
| `tests/integration/test_us16_history_and_bookings.py` | 24 | historical appointments and records retained and new bookings refused, T-16.4 (#70): after a deactivation through the API and the confirmation page; bookings through the API and the booking form, by a receptionist and an administrator; the hospital clock fixed |
| `tests/e2e/test_deactivate_doctor.py` | 3 | browser end-to-end: an administrator deactivates a doctor with a scheduled appointment, cancelling once first; the reception then sees the appointment with the doctor marked inactive and the booking form no longer offers the doctor; receptionists and doctors cannot deactivate (T-16.5, #71) |
| `tests/integration/test_us01_authentication.py` | (shared) | both deactivation routes refuse requests without a CSRF token |

## Acceptance criteria

| US-16 acceptance criterion | Verified by |
| --- | --- |
| Given an active doctor, when an administrator deactivates the doctor, then the profile and historical appointments are retained and new bookings for that doctor are refused. | Deactivation and the profile: `test_us16_doctor_deactivation.py::test_administrators_deactivate_a_doctor_and_the_profile_is_retained` (API and page; only the status changes: name, specialisation, staff account and availability are kept, and the doctor can still sign in), `::test_the_retained_profile_is_still_shown_as_inactive`, `::test_other_doctors_stay_active`, `::test_deactivating_an_inactive_doctor_changes_nothing`, `::test_editing_an_inactive_doctor_keeps_it_inactive`, `::test_an_unknown_doctor_is_not_found` (HTTP 404). Historical appointments: `test_us16_history_and_bookings.py::test_every_appointment_and_record_of_the_doctor_is_retained` (a completed appointment with its record, a cancelled one, one scheduled today and one next week, compared before and after: nothing cancelled or deleted), `::test_the_reception_still_sees_the_appointments_of_the_inactive_doctor` (API and list, marked "Inactive"), `::test_the_inactive_doctor_still_reads_and_completes_their_appointments` (their list, the patient's record and history, and a consultation recorded today), `::test_other_doctors_still_read_the_inactive_doctors_records`, `::test_the_reception_can_still_cancel_a_scheduled_appointment_of_the_inactive_doctor`. New bookings refused: `::test_a_new_booking_with_the_inactive_doctor_is_refused` (the same request accepted while the doctor is active; afterwards HTTP 422 with "Choose an active doctor." at the doctor and nothing saved, through the API and the form, for receptionists and administrators), `::test_a_slot_released_by_a_cancellation_cannot_be_rebooked_with_the_inactive_doctor`, `::test_other_doctors_can_still_be_booked`, `::test_the_booking_form_no_longer_offers_the_inactive_doctor` (neither in the doctor list nor in the weekly availability). In a browser: `test_deactivate_doctor.py::test_deactivate_a_doctor_and_new_bookings_are_refused` (the confirmation counts the scheduled appointment, Cancel changes nothing, confirming marks the profile and the list "Inactive" with the availability kept; the appointment stays scheduled, the reception sees it with the doctor marked inactive, and the booking form no longer offers the doctor). |
| Given a receptionist or doctor, when they attempt to deactivate a doctor, then the system refuses the action. | `test_us16_doctor_deactivation.py::test_receptionists_and_doctors_are_refused` (API and page, HTTP 403, the doctor stays active), `::test_receptionists_and_doctors_cannot_open_the_confirmation` (HTTP 403, nothing of the doctor shown), `::test_a_doctor_cannot_deactivate_their_own_profile`; `test_doctor_pages.py::test_only_administrators_open_the_doctor_pages`; in a browser: `test_deactivate_doctor.py::test_receptionists_and_doctors_cannot_deactivate_doctors` (no Doctors link, HTTP 403 "Access denied" at the confirmation, no button, the doctor stays active) |

## Cases of T-16.3

| Case | Verified by |
| --- | --- |
| Profile retention | criterion 1 above: `::test_administrators_deactivate_a_doctor_and_the_profile_is_retained`, `::test_the_retained_profile_is_still_shown_as_inactive`, `::test_editing_an_inactive_doctor_keeps_it_inactive` |
| Deactivation | criterion 1 above, through the API and the confirmation page, including a repeated deactivation and an unknown doctor |
| Denied access for other roles | criterion 2 above; without a valid session ([requirements.md](../requirements.md) §2.4): `::test_deactivation_without_a_session_is_refused` (API HTTP 401, page HTTP 401 with the login page), `::test_the_confirmation_without_a_session_shows_the_login_page`, `::test_a_deactivated_administrator_can_no_longer_deactivate` |

## Cases of T-16.4

| Case | Verified by |
| --- | --- |
| Retention of historical appointments | criterion 1 above: `test_us16_history_and_bookings.py::test_every_appointment_and_record_of_the_doctor_is_retained` and the four tests after it, through which the reception, the inactive doctor and other doctors still use the history |
| Refusal of new bookings for inactive doctors | criterion 1 above: `::test_a_new_booking_with_the_inactive_doctor_is_refused` and the three tests after it |

## Mutation checks

Each of these faults in the application code made tests of `test_us16_doctor_deactivation.py` fail: the confirmation page deactivating nothing; the availability dropped on deactivation; the doctor's account deactivated too; every doctor deactivated instead of one; receptionists allowed on the API; doctors allowed on the page; receptionists allowed to open the confirmation; an edit that reactivates the doctor.

Each of these faults made tests of `test_us16_history_and_bookings.py` fail: booking that ignores the doctor's status; a booking form that offers every doctor; a deactivation that cancels the scheduled appointments; an inactive doctor's account that no longer finds its profile, and so its appointments; the appointments of an inactive doctor that can no longer be cancelled.

The end-to-end test fails when confirming deactivates nothing, when the booking form offers every doctor, when deactivation cancels the doctor's appointments, when the appointment list has no "Inactive" indicator and when every role may open the confirmation.
