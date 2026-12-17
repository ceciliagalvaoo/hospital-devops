"""Appointment rules: booking (US-04), the appointments each account may see (US-05), the
patients a doctor may open (US-06), cancelling (US-12) and updating an appointment (US-11),
shared by the JSON API and the pages.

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

An update (US-11) follows the same rules, with the patient of the appointment, and the
appointment never conflicts with itself. A slot left unchanged is not checked again: the
availability, the time and the conflict rules apply to new and rescheduled slots only
(docs/tasks.md, US-13), so the reason of an appointment whose doctor changed their availability
can still be corrected.
"""

import os
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, time
from zoneinfo import ZoneInfo

from sqlalchemy import exists, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.doctors import HALF_HOUR
from app.models import (
    APPOINTMENT_LENGTH,
    Appointment,
    AppointmentStatus,
    Doctor,
    Patient,
    Role,
    StaffAccount,
)

REASON_MAX_LENGTH = 200  # the length of appointments.reason
# The hospital's time zone, decided by the Product Owner on 2026-12-01 (#76). Appointment dates
# and times are local and stored without a zone; the zone only says what "now" is.
DEFAULT_TIMEZONE = "Europe/Zagreb"
SLOT_INDEX = "uq_appointments_doctor_slot"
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


def slot_error(
    day: date,
    start: time,
    now: datetime,
    ranges: Iterable[tuple[int, time, time]],
    booked: Iterable[tuple[time, AppointmentStatus]],
) -> str | None:
    """The reason why the slot cannot be booked, as a key of MESSAGES, or None when it can.
    ``ranges`` are the doctor's weekly ranges and ``booked`` the start and status of the
    doctor's appointments on ``day``. A slot that starts now or earlier has passed; only a
    scheduled appointment holds its slot, so cancelled and completed ones release it."""
    if datetime.combine(day, start) <= now:
        return "time_past"
    if not fits_availability(ranges, day, start):
        return "outside_availability"
    if any(begin == start and status is AppointmentStatus.SCHEDULED for begin, status in booked):
        return "slot_taken"
    return None


def booked_slots(db: Session, doctor_id: int, day: date) -> list[tuple[time, AppointmentStatus]]:
    """The start and status of every appointment of the doctor on ``day``."""
    rows = db.execute(
        select(Appointment.start_time, Appointment.status).where(
            Appointment.doctor_id == doctor_id, Appointment.appointment_date == day
        )
    )
    return [(start, status) for start, status in rows]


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
    updating: Appointment | None = None,
) -> BookingDetails:
    """Return the cleaned booking, or raise InvalidBooking listing every bad field. ``now`` is
    the hospital's current local date and time, given by the caller. ``updating`` is the
    appointment being changed (US-11): its slot, when left unchanged, is accepted as it is, so
    it never conflicts with itself; a new slot is checked like a booking, and the appointment's
    own row cannot hold it, since its doctor, date or time differ."""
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

    unchanged = updating is not None and (
        doctor is not None
        and (doctor.id, day, start)
        == (updating.doctor_id, updating.appointment_date, updating.start_time)
    )
    if unchanged:
        pass  # the slot stays as it is: it was valid when booked
    elif day is not None and day < now.date():
        errors["appointment_date"] = MESSAGES["date_past"]
    elif day is not None and start is not None and doctor is not None:
        ranges = [(r.weekday, r.start_time, r.end_time) for r in doctor.availability]
        problem = slot_error(day, start, now, ranges, booked_slots(db, doctor.id, day))
        if problem:
            errors["start_time"] = MESSAGES[problem]
    elif day is not None and start is not None and datetime.combine(day, start) <= now:
        errors["start_time"] = MESSAGES["time_past"]

    text = (reason or "").strip()
    if not text:
        errors["reason"] = MESSAGES["reason_missing"]
    elif len(text) > REASON_MAX_LENGTH:
        errors["reason"] = MESSAGES["reason_too_long"]

    if errors:
        raise InvalidBooking(errors)
    return BookingDetails(patient.id, doctor.id, day, start, text)


def hospital_zone() -> ZoneInfo:
    """The hospital's time zone, from ``HOSPITAL_TIMEZONE`` (default Europe/Zagreb)."""
    return ZoneInfo(os.environ.get("HOSPITAL_TIMEZONE", DEFAULT_TIMEZONE))


def scheduled_from(
    db: Session, day: date, *, doctor_id: int | None = None, patient_id: int | None = None
) -> int:
    """How many scheduled appointments the doctor (US-16) or the patient (US-17) has on ``day``
    or later: they stay booked when the doctor or the patient is deactivated."""
    owner = (
        Appointment.doctor_id == doctor_id
        if doctor_id is not None
        else Appointment.patient_id == patient_id
    )
    return db.scalar(
        select(func.count())
        .select_from(Appointment)
        .where(
            owner,
            Appointment.appointment_date >= day,
            Appointment.status == AppointmentStatus.SCHEDULED,
        )
    )


def hospital_now() -> datetime:
    """The current local date and time of the hospital, without a zone, like the appointment
    dates and times."""
    return datetime.now(hospital_zone()).replace(tzinfo=None)


def hospital_time(moment: datetime) -> datetime:
    """A stored moment (with a zone, such as when a record was saved) as the hospital's local
    date and time, without a zone."""
    return moment.astimezone(hospital_zone()).replace(tzinfo=None)


def create_appointment(db: Session, details: BookingDetails) -> Appointment:
    """Save a validated booking as a scheduled appointment, in one transaction. If another
    booking took the slot after the rules checked it, the partial unique index refuses the
    insert; the transaction is rolled back and the conflict is reported like any other."""
    appointment = Appointment(
        patient_id=details.patient_id,
        doctor_id=details.doctor_id,
        appointment_date=details.appointment_date,
        start_time=details.start_time,
        reason=details.reason,
        status=AppointmentStatus.SCHEDULED,
    )
    db.add(appointment)
    try:
        db.commit()
    except IntegrityError as error:
        db.rollback()
        if SLOT_INDEX in str(error.orig):
            raise InvalidBooking({"start_time": MESSAGES["slot_taken"]}) from error
        raise
    return appointment


class NotYourAppointment(PermissionError):
    """A doctor asked for an appointment of another doctor (docs/requirements.md §2.4)."""


def doctor_profile_of(db: Session, account: StaffAccount) -> Doctor | None:
    """The doctor profile of a staff account, or None when the account has none."""
    return db.scalar(select(Doctor).where(Doctor.staff_account_id == account.id))


def _with_people(statement):
    return statement.options(
        selectinload(Appointment.patient),
        selectinload(Appointment.doctor),
        selectinload(Appointment.cancelled_by),
    )


def appointments_for(db: Session, account: StaffAccount) -> list[Appointment]:
    """The appointments the account may see, by date and time, with every status (US-05): a
    doctor sees only the appointments of their own profile, and none without a profile;
    receptionists and administrators see all of them (RBAC matrix, docs/requirements.md §2.2)."""
    statement = select(Appointment).order_by(
        Appointment.appointment_date, Appointment.start_time, Appointment.id
    )
    if account.role is Role.DOCTOR:
        profile = doctor_profile_of(db, account)
        if profile is None:
            return []
        statement = statement.where(Appointment.doctor_id == profile.id)
    return list(db.scalars(_with_people(statement)))


def visible_appointment(
    db: Session, account: StaffAccount, appointment_id: int
) -> Appointment | None:
    """One appointment for the account: None when it does not exist, NotYourAppointment when a
    doctor asks for an appointment that is not theirs, also through a direct request."""
    appointment = db.scalar(
        _with_people(select(Appointment).where(Appointment.id == appointment_id))
    )
    if appointment is None:
        return None
    if account.role is Role.DOCTOR:
        profile = doctor_profile_of(db, account)
        if profile is None or appointment.doctor_id != profile.id:
            raise NotYourAppointment(appointment_id)
    return appointment


# Decision of the Product Owner for US-06 (2026-12-02): a scheduled or completed appointment
# relates a doctor to a patient; a cancelled one does not, because the doctor never saw them.
RELATING_STATUSES = (AppointmentStatus.SCHEDULED, AppointmentStatus.COMPLETED)


class NotYourPatient(PermissionError):
    """A doctor asked for a patient without an appointment relationship (§2.4)."""


def has_appointment_with(db: Session, doctor_id: int, patient_id: int) -> bool:
    """Whether the doctor has a scheduled or completed appointment with the patient."""
    return db.scalar(
        select(
            exists().where(
                Appointment.doctor_id == doctor_id,
                Appointment.patient_id == patient_id,
                Appointment.status.in_(RELATING_STATUSES),
            )
        )
    )


def patient_for(db: Session, account: StaffAccount, patient_id: int) -> Patient | None:
    """A patient's record for the account (US-06). Receptionists and administrators open any
    patient (None when unknown). A doctor opens only a patient with a scheduled or completed
    appointment with them; otherwise NotYourPatient, also for an id that does not exist, so a
    doctor cannot learn which records exist by altering the identifier."""
    if account.role is Role.DOCTOR:
        profile = doctor_profile_of(db, account)
        if profile is None or not has_appointment_with(db, profile.id, patient_id):
            raise NotYourPatient(patient_id)
    return db.get(Patient, patient_id)


# Decisions of the Product Owner for US-12 (2026-12-09): any scheduled appointment can be
# cancelled, also one whose time has passed without a consultation (a patient who did not come);
# the hospital keeps who cancelled it and when. Completed and cancelled appointments cannot be.
NOT_CANCELLABLE = {
    AppointmentStatus.COMPLETED: "This appointment is completed: its consultation was recorded, "
    "so it cannot be cancelled.",
    AppointmentStatus.CANCELLED: "This appointment is already cancelled.",
}


class NotCancellable(Exception):
    """A cancellation of an appointment that is not scheduled (US-12)."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


def cancel_appointment(
    db: Session, account: StaffAccount, appointment_id: int
) -> Appointment | None:
    """Cancel a scheduled appointment for a receptionist or administrator (US-12): the status
    becomes "cancelled", with who cancelled it and when, and the appointment is kept, so its slot
    is released and its history preserved. None when the appointment does not exist;
    NotCancellable when it is completed or already cancelled.

    One UPDATE changes the status only while it is still scheduled. Recording a consultation
    locks the appointment row first (app/consultations.py), so a cancellation and a consultation
    of the same appointment cannot both succeed: the second one finds it no longer scheduled."""
    cancelled = db.execute(
        update(Appointment)
        .where(Appointment.id == appointment_id, Appointment.status == AppointmentStatus.SCHEDULED)
        .values(
            status=AppointmentStatus.CANCELLED, cancelled_at=func.now(), cancelled_by_id=account.id
        )
        .returning(Appointment.id)
    ).scalar_one_or_none()
    if cancelled is None:
        db.rollback()
        appointment = db.get(Appointment, appointment_id)
        if appointment is None:
            return None
        raise NotCancellable(NOT_CANCELLABLE[appointment.status])
    db.commit()
    return db.scalars(_with_people(select(Appointment).where(Appointment.id == cancelled))).one()


# Like a cancellation, only a scheduled appointment can be updated (US-11).
NOT_UPDATABLE = {
    AppointmentStatus.COMPLETED: "This appointment is completed: its consultation was recorded, "
    "so it cannot be changed.",
    AppointmentStatus.CANCELLED: "This appointment is cancelled, so it cannot be changed. "
    "Book a new appointment instead.",
}


class NotUpdatable(Exception):
    """An update of an appointment that is not scheduled (US-11)."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


def updatable_appointment(db: Session, appointment_id: int) -> Appointment | None:
    """The scheduled appointment to update, locked for the rest of the transaction, like a
    consultation locks it (app/consultations.py), so an update cannot overwrite a consultation
    or a cancellation saved at the same moment. None when it does not exist; NotUpdatable when
    it is completed or cancelled."""
    appointment = db.scalar(
        select(Appointment).where(Appointment.id == appointment_id).with_for_update()
    )
    if appointment is None:
        db.rollback()
        return None
    if appointment.status is not AppointmentStatus.SCHEDULED:
        db.rollback()
        raise NotUpdatable(NOT_UPDATABLE[appointment.status])
    return appointment


def update_appointment(
    db: Session,
    appointment_id: int,
    doctor_id: str | None,
    appointment_date: str | None,
    start_time: str | None,
    reason: str | None,
    now: datetime,
) -> Appointment | None:
    """Change the doctor, date, start time and reason of a scheduled appointment for a
    receptionist or administrator (US-11), with the rules of a booking and the patient of the
    appointment, which stays the same. None when the appointment does not exist; NotUpdatable
    when it is not scheduled; InvalidBooking listing every bad field, and nothing changes. If
    another booking took the new slot after the rules checked it, the partial unique index
    refuses the change, reported like any other conflict."""
    appointment = updatable_appointment(db, appointment_id)
    if appointment is None:
        return None
    try:
        details = validate_booking(
            db,
            str(appointment.patient_id),
            doctor_id,
            appointment_date,
            start_time,
            reason,
            now=now,
            updating=appointment,
        )
    except InvalidBooking:
        db.rollback()  # releases the lock on the appointment
        raise
    appointment.doctor_id = details.doctor_id
    appointment.appointment_date = details.appointment_date
    appointment.start_time = details.start_time
    appointment.reason = details.reason
    try:
        db.commit()
    except IntegrityError as error:
        db.rollback()
        if SLOT_INDEX in str(error.orig):
            raise InvalidBooking({"start_time": MESSAGES["slot_taken"]}) from error
        raise
    return db.scalars(
        _with_people(select(Appointment).where(Appointment.id == appointment_id))
    ).one()
