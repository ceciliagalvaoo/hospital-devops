"""Unit tests of the booking validator's slot rules (T-04.8): availability boundaries,
conflicting slots and cancelled or completed appointments. No database: the rules take the
doctor's weekly ranges and the day's appointments as values. Synthetic data only.
"""

from datetime import date, datetime, time

import pytest

from app.appointments import SLOT_MINUTES, fits_availability, slot_error
from app.models import AppointmentStatus, Weekday

MONDAY = date(2027, 3, 1)
TUESDAY = date(2027, 3, 2)
BEFORE = datetime(2027, 2, 26, 10, 0)  # a moment before every slot below
MORNING = (Weekday.MONDAY, time(8), time(12))
AFTERNOON = (Weekday.MONDAY, time(14), time(18))
RANGES = [MORNING, AFTERNOON]

SCHEDULED = AppointmentStatus.SCHEDULED
CANCELLED = AppointmentStatus.CANCELLED
COMPLETED = AppointmentStatus.COMPLETED


def test_an_appointment_takes_one_half_hour_slot():
    assert SLOT_MINUTES == 30


# ---------------------------------------------------------------- availability boundaries


@pytest.mark.parametrize(
    "start",
    [time(8), time(8, 30), time(11, 30), time(14), time(17, 30)],
    ids=["first-slot", "second-slot", "last-morning-slot", "first-afternoon", "last-slot"],
)
def test_slots_inside_a_range_fit(start):
    assert fits_availability(RANGES, MONDAY, start)


@pytest.mark.parametrize(
    "start",
    [time(7, 30), time(12), time(12, 30), time(13, 30), time(18), time(23, 30), time(0)],
    ids=["before", "at-the-end", "between", "just-before-afternoon", "after", "late", "midnight"],
)
def test_slots_outside_every_range_do_not_fit(start):
    assert not fits_availability(RANGES, MONDAY, start)


def test_a_slot_on_a_weekday_without_ranges_does_not_fit():
    assert not fits_availability(RANGES, TUESDAY, time(9))


def test_no_ranges_means_no_slot():
    assert not fits_availability([], MONDAY, time(9))


def test_adjacent_ranges_join_into_one_working_period():
    ranges = [(Weekday.MONDAY, time(8), time(9)), (Weekday.MONDAY, time(9), time(10))]

    assert fits_availability(ranges, MONDAY, time(8, 30))
    assert fits_availability(ranges, MONDAY, time(9))


@pytest.mark.parametrize(
    ("end", "fits"),
    [(time(9, 29), False), (time(9, 30), True), (time(9, 45), True)],
    ids=["one-minute-short", "exact", "longer"],
)
def test_a_slot_must_end_within_the_range(end, fits):
    # Ranges are on the half-hour grid when entered through the forms, but the database
    # accepts other minutes, so the end of the slot is compared to the minute.
    assert fits_availability([(Weekday.MONDAY, time(8), end)], MONDAY, time(9)) is fits


def test_a_slot_must_start_within_the_range():
    assert not fits_availability([(Weekday.MONDAY, time(9, 15), time(12))], MONDAY, time(9))


def test_a_slot_cannot_run_past_midnight():
    assert not fits_availability([(Weekday.MONDAY, time(23), time(23, 59))], MONDAY, time(23, 30))


# ---------------------------------------------------------------- past slots


@pytest.mark.parametrize(
    ("now", "expected"),
    [
        (datetime(2027, 3, 1, 8, 59), None),
        (datetime(2027, 3, 1, 9, 0), "time_past"),
        (datetime(2027, 3, 1, 9, 1), "time_past"),
        (datetime(2027, 3, 2, 0, 0), "time_past"),
    ],
    ids=["one-minute-before", "starting-now", "one-minute-after", "next-day"],
)
def test_a_slot_is_bookable_only_before_it_starts(now, expected):
    assert slot_error(MONDAY, time(9), now, RANGES, []) == expected


def test_a_past_slot_is_reported_before_the_availability():
    assert slot_error(MONDAY, time(7), datetime(2027, 3, 1, 10), RANGES, []) == "time_past"


# ---------------------------------------------------------------- conflicting slots


def test_a_free_slot_has_no_error():
    assert slot_error(MONDAY, time(9), BEFORE, RANGES, []) is None


def test_a_slot_held_by_a_scheduled_appointment_conflicts():
    assert slot_error(MONDAY, time(9), BEFORE, RANGES, [(time(9), SCHEDULED)]) == "slot_taken"


@pytest.mark.parametrize("held", [time(8, 30), time(9, 30)], ids=["slot-before", "slot-after"])
def test_adjacent_slots_do_not_conflict(held):
    assert slot_error(MONDAY, time(9), BEFORE, RANGES, [(held, SCHEDULED)]) is None


def test_a_slot_outside_the_availability_is_reported_before_a_conflict():
    booked = [(time(12, 30), SCHEDULED)]

    assert slot_error(MONDAY, time(12, 30), BEFORE, RANGES, booked) == "outside_availability"


# ---------------------------------------------------------------- cancelled and completed


@pytest.mark.parametrize("status", [CANCELLED, COMPLETED])
def test_cancelled_and_completed_appointments_release_the_slot(status):
    assert slot_error(MONDAY, time(9), BEFORE, RANGES, [(time(9), status)]) is None


def test_a_scheduled_appointment_conflicts_next_to_a_cancelled_one_in_the_same_slot():
    booked = [(time(9), CANCELLED), (time(9), SCHEDULED)]

    assert slot_error(MONDAY, time(9), BEFORE, RANGES, booked) == "slot_taken"


def test_every_status_is_known():
    # A new status must decide here whether it holds its slot.
    assert set(AppointmentStatus) == {SCHEDULED, CANCELLED, COMPLETED}
