"""Integration tests for the booking rules of US-04 (T-04.2). Synthetic data only.

The systematic boundary tests of the validator are T-04.8 (#81); the acceptance and access
tests of US-04 are T-04.5 (#78).
"""

from datetime import date, datetime, time

import pytest

from app.appointments import (
    MESSAGES,
    BookingDetails,
    InvalidBooking,
    booked_slots,
    fits_availability,
    validate_booking,
)
from app.models import (
    Appointment,
    AppointmentStatus,
    AvailabilityRange,
    Doctor,
    Patient,
    Role,
    Specialisation,
    StaffAccount,
    Weekday,
)

MONDAY = date(2027, 3, 1)
NOW = datetime(2027, 2, 26, 10, 0)  # a Friday, before the booked Monday


def make_doctor(db_session, login: str, active: bool = True) -> Doctor:
    account = StaffAccount(login=login, role=Role.DOCTOR)
    account.set_password("synthetic-password")
    doctor = Doctor(
        account=account,
        full_name="Dr Synthetic",
        specialisation=Specialisation.NEUROLOGY,
        is_active=active,
    )
    doctor.availability = [
        AvailabilityRange(weekday=Weekday.MONDAY, start_time=time(8), end_time=time(12)),
        AvailabilityRange(weekday=Weekday.MONDAY, start_time=time(14), end_time=time(18)),
    ]
    db_session.add(doctor)
    db_session.commit()
    return doctor


def make_patient(db_session, active: bool = True) -> Patient:
    patient = Patient(
        full_name="Synthetic Patient", date_of_birth=date(1990, 5, 17), is_active=active
    )
    db_session.add(patient)
    db_session.commit()
    return patient


@pytest.fixture
def doctor(db_session) -> Doctor:
    return make_doctor(db_session, "synthetic.doctor")


@pytest.fixture
def patient(db_session) -> Patient:
    return make_patient(db_session)


def booking(patient, doctor, **fields) -> dict:
    return {
        "patient_id": str(patient.id),
        "doctor_id": str(doctor.id),
        "appointment_date": "2027-03-01",
        "start_time": "09:00",
        "reason": "Synthetic follow-up",
    } | fields


def validate(db_session, data: dict, now: datetime = NOW) -> BookingDetails:
    return validate_booking(db_session, now=now, **data)


def errors_of(db_session, data: dict, now: datetime = NOW) -> dict[str, str]:
    with pytest.raises(InvalidBooking) as raised:
        validate(db_session, data, now)
    return raised.value.errors


def book(db_session, patient, doctor, start=time(9), status=AppointmentStatus.SCHEDULED):
    db_session.add(
        Appointment(
            patient=patient,
            doctor=doctor,
            appointment_date=MONDAY,
            start_time=start,
            reason="Synthetic booking",
            status=status,
        )
    )
    db_session.commit()


def test_a_valid_booking_is_cleaned(db_session, patient, doctor):
    data = booking(patient, doctor, reason="  Synthetic follow-up  ", start_time=" 09:30 ")

    assert validate(db_session, data) == BookingDetails(
        patient.id, doctor.id, MONDAY, time(9, 30), "Synthetic follow-up"
    )


def test_every_missing_field_is_reported_at_once(db_session):
    data = {
        "patient_id": "",
        "doctor_id": None,
        "appointment_date": " ",
        "start_time": "",
        "reason": "",
    }

    assert errors_of(db_session, data) == {
        "patient_id": MESSAGES["patient_missing"],
        "doctor_id": MESSAGES["doctor_missing"],
        "appointment_date": MESSAGES["date_missing"],
        "start_time": MESSAGES["time_missing"],
        "reason": MESSAGES["reason_missing"],
    }


@pytest.mark.parametrize("value", ["999999", "abc", "-1", "12345678901234567890"])
def test_unknown_patients_and_doctors_are_refused(db_session, patient, doctor, value):
    errors = errors_of(db_session, booking(patient, doctor, patient_id=value, doctor_id=value))

    assert errors == {
        "patient_id": MESSAGES["patient_unavailable"],
        "doctor_id": MESSAGES["doctor_unavailable"],
    }


def test_inactive_patients_and_doctors_are_refused(db_session):
    patient = make_patient(db_session, active=False)
    doctor = make_doctor(db_session, "synthetic.doctor.inactive", active=False)

    assert errors_of(db_session, booking(patient, doctor)) == {
        "patient_id": MESSAGES["patient_unavailable"],
        "doctor_id": MESSAGES["doctor_unavailable"],
    }


@pytest.mark.parametrize(
    ("fields", "expected"),
    [
        ({"appointment_date": "01/03/2027"}, {"appointment_date": "date_invalid"}),
        ({"appointment_date": "2027-02-30"}, {"appointment_date": "date_invalid"}),
        ({"start_time": "09:15"}, {"start_time": "time_invalid"}),
        ({"start_time": "9:00"}, {"start_time": "time_invalid"}),
        ({"start_time": "24:00"}, {"start_time": "time_invalid"}),
        ({"reason": "r" * 201}, {"reason": "reason_too_long"}),
    ],
    ids=["date-format", "no-such-date", "off-grid", "one-digit-hour", "hour-24", "long-reason"],
)
def test_malformed_values_are_identified(db_session, patient, doctor, fields, expected):
    errors = errors_of(db_session, booking(patient, doctor, **fields))

    assert errors == {key: MESSAGES[message] for key, message in expected.items()}


def test_a_reason_of_the_maximum_length_is_valid(db_session, patient, doctor):
    assert validate(db_session, booking(patient, doctor, reason="r" * 200)).reason == "r" * 200


@pytest.mark.parametrize(
    ("now", "expected"),
    [
        (datetime(2027, 3, 2, 8, 0), {"appointment_date": "date_past"}),
        (datetime(2027, 3, 1, 9, 0), {"start_time": "time_past"}),  # starting now
        (datetime(2027, 3, 1, 9, 10), {"start_time": "time_past"}),
    ],
    ids=["earlier-day", "starting-now", "earlier-today"],
)
def test_past_slots_are_refused(db_session, patient, doctor, now, expected):
    errors = errors_of(db_session, booking(patient, doctor), now)

    assert errors == {key: MESSAGES[message] for key, message in expected.items()}


def test_a_later_slot_today_is_valid(db_session, patient, doctor):
    details = validate(db_session, booking(patient, doctor), datetime(2027, 3, 1, 8, 59))

    assert details.start_time == time(9)


@pytest.mark.parametrize(
    "fields",
    [
        {"start_time": "07:30"},  # before the first range
        {"start_time": "12:00"},  # starts where the range ends
        {"start_time": "12:30"},  # between the ranges
        {"start_time": "18:00"},  # after the last range
        {"appointment_date": "2027-03-02"},  # a Tuesday, no range
    ],
    ids=["before", "at-the-end", "between", "after", "other-weekday"],
)
def test_slots_outside_the_availability_are_refused(db_session, patient, doctor, fields):
    errors = errors_of(db_session, booking(patient, doctor, **fields))

    assert errors == {"start_time": MESSAGES["outside_availability"]}


@pytest.mark.parametrize("start", ["08:00", "11:30", "14:00", "17:30"])
def test_slots_at_the_edges_of_a_range_are_valid(db_session, patient, doctor, start):
    assert (
        validate(db_session, booking(patient, doctor, start_time=start)).start_time.isoformat(
            "minutes"
        )
        == start
    )


def test_a_slot_held_by_a_scheduled_appointment_is_refused(db_session, patient, doctor):
    book(db_session, patient, doctor)

    errors = errors_of(db_session, booking(patient, doctor))

    assert errors == {"start_time": MESSAGES["slot_taken"]}


@pytest.mark.parametrize("status", [AppointmentStatus.CANCELLED, AppointmentStatus.COMPLETED])
def test_cancelled_and_completed_appointments_release_the_slot(db_session, patient, doctor, status):
    book(db_session, patient, doctor, status=status)

    assert validate(db_session, booking(patient, doctor)).start_time == time(9)


def test_other_slots_and_other_doctors_are_free(db_session, patient, doctor):
    other = make_doctor(db_session, "synthetic.doctor.other")
    book(db_session, patient, doctor)

    validate(db_session, booking(patient, doctor, start_time="09:30"))
    validate(db_session, booking(patient, other))
    assert booked_slots(db_session, doctor.id, MONDAY) == [(time(9), AppointmentStatus.SCHEDULED)]
    assert booked_slots(db_session, other.id, MONDAY) == []
    assert booked_slots(db_session, doctor.id, date(2027, 3, 8)) == []


def test_the_slot_is_checked_only_when_its_parts_are_valid(db_session, patient, doctor):
    book(db_session, patient, doctor)

    errors = errors_of(db_session, booking(patient, doctor, doctor_id="999999"))

    assert errors == {"doctor_id": MESSAGES["doctor_unavailable"]}


def test_fits_availability_compares_whole_slots():
    ranges = [(Weekday.MONDAY, time(8), time(9))]

    assert fits_availability(ranges, MONDAY, time(8))
    assert fits_availability(ranges, MONDAY, time(8, 30))
    assert not fits_availability(ranges, MONDAY, time(9))
    assert not fits_availability([], MONDAY, time(8))
    # The database accepts ranges off the half-hour grid (only the forms enforce it), so a
    # slot must end within the range, not only start in it.
    assert not fits_availability([(Weekday.MONDAY, time(8), time(9, 15))], MONDAY, time(9))


def test_a_past_slot_is_reported_even_with_an_unknown_doctor(db_session, patient, doctor):
    data = booking(patient, doctor, doctor_id="999999")

    errors = errors_of(db_session, data, datetime(2027, 3, 1, 9, 10))

    assert errors == {
        "doctor_id": MESSAGES["doctor_unavailable"],
        "start_time": MESSAGES["time_past"],
    }
