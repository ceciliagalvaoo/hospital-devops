"""Recording a consultation (US-07), shared by the JSON API and the consultation form.

Only the doctor of an appointment records its consultation, and only while the appointment is
scheduled. The visit date, the diagnosis and the notes are required; the visit date lies
between the appointment's date and today (the hospital's date). Every invalid field is reported
at once.

Saving the medical record and completing the appointment happen in one transaction: the
appointment row is locked first, so two submissions for the same appointment cannot both
succeed, and if anything fails neither the record nor the new status is saved. The unique
appointment of the medical records table (migration 0007) is the final guard.
"""

from dataclasses import dataclass
from datetime import date

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.appointments import NotYourAppointment, doctor_profile_of
from app.models import (
    DIAGNOSIS_MAX_LENGTH,
    NOTES_MAX_LENGTH,
    Appointment,
    AppointmentStatus,
    MedicalRecord,
    StaffAccount,
)

RECORD_INDEX = "uq_medical_records_appointment_id"

MESSAGES = {
    "visit_date_missing": "Enter the visit date.",
    "visit_date_invalid": "Enter a valid date, as YYYY-MM-DD.",
    "visit_date_before": "The visit date cannot be before the appointment's date, {day}.",
    "visit_date_future": "The visit date cannot be in the future.",
    "appointment_upcoming": "This appointment is on {day}. Record the consultation from that day.",
    "diagnosis_missing": "Enter the diagnosis.",
    "diagnosis_too_long": f"The diagnosis can have at most {DIAGNOSIS_MAX_LENGTH} characters.",
    "notes_missing": "Enter the notes of the consultation.",
    "notes_too_long": f"The notes can have at most {NOTES_MAX_LENGTH} characters.",
}

NOT_SCHEDULED = {
    AppointmentStatus.COMPLETED: (
        "This consultation has already been recorded: the appointment is completed."
    ),
    AppointmentStatus.CANCELLED: "This appointment was cancelled; no consultation can be recorded.",
}


@dataclass(frozen=True)
class ConsultationDetails:
    visit_date: date
    diagnosis: str
    notes: str


class InvalidConsultation(ValueError):
    """The submitted consultation is invalid; ``errors`` maps each field to its message."""

    def __init__(self, errors: dict[str, str]) -> None:
        super().__init__(errors)
        self.errors = errors


class NotRecordable(Exception):
    """The appointment is not scheduled (completed or cancelled); ``message`` says why."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


def validate_consultation(
    appointment_date: date,
    visit_date: str | None,
    diagnosis: str | None,
    notes: str | None,
    today: date,
) -> ConsultationDetails:
    """Return the cleaned consultation, or raise InvalidConsultation listing every bad field.
    ``today`` is the hospital's current date, given by the caller."""
    errors: dict[str, str] = {}

    visit = None
    visit_text = (visit_date or "").strip()
    if appointment_date > today:
        errors["visit_date"] = MESSAGES["appointment_upcoming"].format(day=appointment_date)
    elif not visit_text:
        errors["visit_date"] = MESSAGES["visit_date_missing"]
    else:
        try:
            visit = date.fromisoformat(visit_text)
        except ValueError:
            errors["visit_date"] = MESSAGES["visit_date_invalid"]
        else:
            if visit < appointment_date:
                errors["visit_date"] = MESSAGES["visit_date_before"].format(day=appointment_date)
            elif visit > today:
                errors["visit_date"] = MESSAGES["visit_date_future"]

    clean = {}
    for field, limit in (("diagnosis", DIAGNOSIS_MAX_LENGTH), ("notes", NOTES_MAX_LENGTH)):
        text = ({"diagnosis": diagnosis, "notes": notes}[field] or "").strip()
        if not text:
            errors[field] = MESSAGES[f"{field}_missing"]
        elif len(text) > limit:
            errors[field] = MESSAGES[f"{field}_too_long"]
        clean[field] = text

    if errors:
        raise InvalidConsultation(errors)
    return ConsultationDetails(visit, clean["diagnosis"], clean["notes"])


def recordable_appointment(
    db: Session, account: StaffAccount, appointment_id: int
) -> Appointment | None:
    """The appointment whose consultation the doctor may record, locked for the rest of the
    transaction: None when it does not exist, NotYourAppointment when it belongs to another
    doctor (or the account has no doctor profile), NotRecordable when it is not scheduled."""
    appointment = db.scalar(
        select(Appointment).where(Appointment.id == appointment_id).with_for_update()
    )
    if appointment is None:
        return None
    profile = doctor_profile_of(db, account)
    if profile is None or appointment.doctor_id != profile.id:
        raise NotYourAppointment(appointment_id)
    if appointment.status is not AppointmentStatus.SCHEDULED:
        raise NotRecordable(NOT_SCHEDULED[appointment.status])
    return appointment


def record_consultation(
    db: Session, appointment: Appointment, details: ConsultationDetails
) -> MedicalRecord:
    """Save the medical record and mark the appointment completed, in one transaction. If a
    record for the appointment was saved in the meantime, nothing is saved and the appointment
    is reported as already completed."""
    record = MedicalRecord(
        appointment_id=appointment.id,
        patient_id=appointment.patient_id,
        doctor_id=appointment.doctor_id,
        visit_date=details.visit_date,
        diagnosis=details.diagnosis,
        notes=details.notes,
    )
    appointment.status = AppointmentStatus.COMPLETED
    db.add(record)
    try:
        db.commit()
    except IntegrityError as error:
        db.rollback()
        if RECORD_INDEX in str(error.orig):
            raise NotRecordable(NOT_SCHEDULED[AppointmentStatus.COMPLETED]) from error
        raise
    return record
