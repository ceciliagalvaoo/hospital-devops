"""Appointment booking rules (US-04), shared by the JSON API and the pages.

A booking names an active patient, an active doctor, the hospital's local date and a start
time on the half hour, and a required reason. The appointment takes one 30-minute slot, which
must not have passed, must lie within one of the doctor's weekly availability ranges and must
not be held by another scheduled appointment of the same doctor. Every invalid field is
reported at once; the slot itself is checked only when its parts are valid, and its error is
reported at the start time.

The rules here give a clear message before saving. The partial unique index of the
appointments table (migration 0006) is the final guard against two bookings of the same slot
arriving at the same time; the transactional creation (T-04.3) reports that case with the
same message.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, time

from sqlalchemy import exists, select
from sqlalchemy.orm import Session

from app.doctors import HALF_HOUR
from app.models import APPOINTMENT_LENGTH, Appointment, AppointmentStatus, Doctor, Patient

REASON_MAX_LENGTH = 200  # the length of appointments.reason
SLOT_MINUTES = int(APPOINTMENT_LENGTH.total_seconds() // 60)

MESSAGES = {
    "patient_missing": "Choose the patient.",
    "patient_unavailable": "Choose an active patient.",
    "doctor_missing": "Choose the doctor.",
    "doctor_unavailable": "Choose an active doctor.",
    "date_missing": "Enter the date of the appointment.",
    "date_invalid": "Enter a valid date, as YYYY-MM-DD.",
    "time_missing": "Enter the start time.",
    "time_invalid": "Enter a start time on the half hour, as HH:MM, for example 09:00 or 14:30.",
    "date_past": "This date has passed. Choose today or a later date.",
    "time_past": "This time has passed. Choose a later time.",
    "outside_availability": (
        "The doctor does not work at this time. Choose a time within the doctor's weekly "
        "availability."
    ),
    "slot_taken": (
        "The doctor already has an appointment at this date and time. Choose another time."
    ),
    "reason_missing": "Enter the reason for the appointment.",
    "reason_too_long": f"The reason can have at most {REASON_MAX_LENGTH} characters.",
}


@dataclass(frozen=True)
class BookingDetails:
    patient_id: int
    doctor_id: int
    appointment_date: date
    start_time: time
    reason: str


class InvalidBooking(ValueError):
    """The submitted booking is invalid; ``errors`` maps each field to its message."""

    def __init__(self, errors: dict[str, str]) -> None:
        super().__init__("Invalid appointment data.")
        self.errors = errors


def _minutes(moment: time) -> int:
    return moment.hour * 60 + moment.minute


def fits_availability(ranges: Iterable[tuple[int, time, time]], day: date, start: time) -> bool:
    """Whether the slot starting at ``start`` on ``day`` lies entirely within one weekly range
    (weekday, start, end) of that weekday. A slot may start at the start of a range and end at
    its end; it may not run past the end."""
    first, last = _minutes(start), _minutes(start) + SLOT_MINUTES
    return any(
        weekday == day.weekday() and _minutes(begin) <= first and last <= _minutes(end)
        for weekday, begin, end in ranges
    )


def slot_is_taken(db: Session, doctor_id: int, day: date, start: time) -> bool:
    """Whether the doctor has a scheduled appointment in that slot. Cancelled and completed
    appointments do not hold their slot."""
    return db.scalar(
        select(
            exists().where(
                Appointment.doctor_id == doctor_id,
                Appointment.appointment_date == day,
                Appointment.start_time == start,
                Appointment.status == AppointmentStatus.SCHEDULED,
            )
        )
    )


def _active(db: Session, model, value: str | None, missing: str, unavailable: str, errors, key):
    text = (value or "").strip()
    if not text:
        errors[key] = MESSAGES[missing]
        return None
    # Ids are database integers; longer numbers cannot exist and would overflow the query.
    record = db.get(model, int(text)) if text.isdigit() and len(text) <= 9 else None
    if record is None or not record.is_active:
        errors[key] = MESSAGES[unavailable]
        return None
    return record


def validate_booking(
    db: Session,
    patient_id: str | None,
    doctor_id: str | None,
    appointment_date: str | None,
    start_time: str | None,
    reason: str | None,
    now: datetime,
) -> BookingDetails:
    """Return the cleaned booking, or raise InvalidBooking listing every bad field. ``now`` is
    the hospital's current local date and time, given by the caller."""
    errors: dict[str, str] = {}

    patient = _active(
        db, Patient, patient_id, "patient_missing", "patient_unavailable", errors, "patient_id"
    )
    doctor = _active(
        db, Doctor, doctor_id, "doctor_missing", "doctor_unavailable", errors, "doctor_id"
    )

    day = None
    day_text = (appointment_date or "").strip()
    if not day_text:
        errors["appointment_date"] = MESSAGES["date_missing"]
    else:
        try:
            day = date.fromisoformat(day_text)
        except ValueError:
            errors["appointment_date"] = MESSAGES["date_invalid"]

    start = None
    time_text = (start_time or "").strip()
    if not time_text:
        errors["start_time"] = MESSAGES["time_missing"]
    elif not HALF_HOUR.match(time_text):
        errors["start_time"] = MESSAGES["time_invalid"]
    else:
        start = time.fromisoformat(time_text)

    if day is not None and day < now.date():
        errors["appointment_date"] = MESSAGES["date_past"]
    elif day is not None and start is not None:
        if datetime.combine(day, start) <= now:
            errors["start_time"] = MESSAGES["time_past"]
        elif doctor is not None:
            ranges = [(r.weekday, r.start_time, r.end_time) for r in doctor.availability]
            if not fits_availability(ranges, day, start):
                errors["start_time"] = MESSAGES["outside_availability"]
            elif slot_is_taken(db, doctor.id, day, start):
                errors["start_time"] = MESSAGES["slot_taken"]

    text = (reason or "").strip()
    if not text:
        errors["reason"] = MESSAGES["reason_missing"]
    elif len(text) > REASON_MAX_LENGTH:
        errors["reason"] = MESSAGES["reason_too_long"]

    if errors:
        raise InvalidBooking(errors)
    return BookingDetails(patient.id, doctor.id, day, start, text)
