"""JSON API for appointments: booking (US-04), the appointment list (US-05), recording a
consultation (US-07), cancelling an appointment (US-12) and updating one (US-11).

Receptionists and administrators book appointments, following the RBAC matrix
(docs/requirements.md §2.2); doctors receive HTTP 403. Every role reads appointments: doctors
only their own, and HTTP 403 for an appointment of another doctor (§2.4). Only the doctor of an
appointment records its consultation; receptionists and administrators receive HTTP 403.
Receptionists and administrators cancel and update appointments; doctors receive HTTP 403
(§2.2).
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Form, HTTPException, status
from fastapi.responses import JSONResponse
from starlette.responses import Response

from app.access import DbSession, require_roles
from app.appointments import (
    InvalidBooking,
    NotCancellable,
    NotUpdatable,
    NotYourAppointment,
    appointments_for,
    cancel_appointment,
    create_appointment,
    hospital_now,
    update_appointment,
    validate_booking,
    visible_appointment,
)
from app.consultations import (
    InvalidConsultation,
    NotRecordable,
    record_consultation,
    recordable_appointment,
    validate_consultation,
)
from app.models import Appointment, MedicalRecord, Role, StaffAccount

router = APIRouter(prefix="/api/appointments", tags=["appointments"])

INVALID_BOOKING = "Invalid appointment data."
INVALID_CONSULTATION = "Invalid consultation data."

Scheduler = Annotated[StaffAccount, Depends(require_roles(Role.RECEPTIONIST, Role.ADMINISTRATOR))]
Reader = Annotated[
    StaffAccount, Depends(require_roles(Role.RECEPTIONIST, Role.DOCTOR, Role.ADMINISTRATOR))
]
NOT_YOUR_APPOINTMENT = "This appointment belongs to another doctor."
DoctorAccount = Annotated[StaffAccount, Depends(require_roles(Role.DOCTOR))]


def appointment_response(appointment: Appointment) -> dict[str, str | int | None]:
    cancelled_by = appointment.cancelled_by
    return {
        "id": appointment.id,
        "record_number": appointment.patient.record_number,
        "patient_name": appointment.patient.full_name,
        "doctor_id": appointment.doctor_id,
        "doctor_name": appointment.doctor.full_name,
        "appointment_date": appointment.appointment_date.isoformat(),
        "start_time": appointment.start_time.isoformat("minutes"),
        "end_time": appointment.end_time.isoformat("minutes"),
        "reason": appointment.reason,
        "status": appointment.status.value,
        "cancelled_at": appointment.cancelled_at.isoformat() if appointment.cancelled_at else None,
        "cancelled_by": cancelled_by.login if cancelled_by else None,
    }


@router.post("", status_code=status.HTTP_201_CREATED, response_model=None)
def book(
    db: DbSession,
    account: Scheduler,
    patient_id: Annotated[str, Form()] = "",
    doctor_id: Annotated[str, Form()] = "",
    appointment_date: Annotated[str, Form()] = "",
    start_time: Annotated[str, Form()] = "",
    reason: Annotated[str, Form()] = "",
) -> dict[str, str | int | None] | Response:
    """Book a 30-minute appointment with status "scheduled". Invalid data, a past slot, a slot
    outside the doctor's availability or a slot already booked return HTTP 422 with a message
    for each field, and nothing is saved."""
    try:
        details = validate_booking(
            db, patient_id, doctor_id, appointment_date, start_time, reason, now=hospital_now()
        )
        appointment = create_appointment(db, details)
    except InvalidBooking as invalid:
        return JSONResponse(
            {"detail": INVALID_BOOKING, "errors": invalid.errors},
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        )
    return appointment_response(appointment)


@router.get("")
def list_appointments(db: DbSession, account: Reader) -> list[dict[str, str | int | None]]:
    """The appointments the account may see, by date and time: a doctor's own only."""
    return [appointment_response(item) for item in appointments_for(db, account)]


@router.get("/{appointment_id}")
def read_appointment(
    db: DbSession, account: Reader, appointment_id: int
) -> dict[str, str | int | None]:
    """One appointment; HTTP 403 when a doctor asks for another doctor's, 404 when unknown."""
    try:
        appointment = visible_appointment(db, account, appointment_id)
    except NotYourAppointment as refused:
        raise HTTPException(status.HTTP_403_FORBIDDEN, NOT_YOUR_APPOINTMENT) from refused
    if appointment is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not Found")
    return appointment_response(appointment)


def record_response(record: MedicalRecord, appointment: Appointment) -> dict[str, str | int]:
    return {
        "appointment_id": appointment.id,
        "status": appointment.status.value,
        "visit_date": record.visit_date.isoformat(),
        "diagnosis": record.diagnosis,
        "notes": record.notes,
    }


@router.post(
    "/{appointment_id}/consultation", status_code=status.HTTP_201_CREATED, response_model=None
)
def record(
    db: DbSession,
    account: DoctorAccount,
    appointment_id: int,
    visit_date: Annotated[str, Form()] = "",
    diagnosis: Annotated[str, Form()] = "",
    notes: Annotated[str, Form()] = "",
) -> dict[str, str | int] | Response:
    """Record the consultation of one of the doctor's scheduled appointments and complete it
    (US-07). HTTP 403 for another doctor's appointment, 404 for an unknown one, 409 when it is
    not scheduled, and 422 with a message for each invalid field; nothing is saved then."""
    try:
        appointment = recordable_appointment(db, account, appointment_id)
    except NotYourAppointment as refused:
        raise HTTPException(status.HTTP_403_FORBIDDEN, NOT_YOUR_APPOINTMENT) from refused
    except NotRecordable as refused:
        raise HTTPException(status.HTTP_409_CONFLICT, refused.message) from refused
    if appointment is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not Found")
    try:
        details = validate_consultation(
            appointment.appointment_date, visit_date, diagnosis, notes, hospital_now().date()
        )
        saved = record_consultation(db, appointment, details)
    except InvalidConsultation as invalid:
        db.rollback()  # releases the lock on the appointment
        return JSONResponse(
            {"detail": INVALID_CONSULTATION, "errors": invalid.errors},
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        )
    except NotRecordable as refused:
        raise HTTPException(status.HTTP_409_CONFLICT, refused.message) from refused
    return record_response(saved, appointment)


@router.post("/{appointment_id}/cancel")
def cancel(db: DbSession, account: Scheduler, appointment_id: int) -> dict[str, str | int | None]:
    """Cancel a scheduled appointment (US-12): the status becomes "cancelled" with who cancelled
    it and when, the appointment is kept and its slot can be booked again. HTTP 404 for an unknown
    appointment and 409 when it is completed or already cancelled; nothing changes then."""
    try:
        appointment = cancel_appointment(db, account, appointment_id)
    except NotCancellable as refused:
        raise HTTPException(status.HTTP_409_CONFLICT, refused.message) from refused
    if appointment is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not Found")
    return appointment_response(appointment)


@router.post("/{appointment_id}", response_model=None)
def update(
    db: DbSession,
    account: Scheduler,
    appointment_id: int,
    doctor_id: Annotated[str, Form()] = "",
    appointment_date: Annotated[str, Form()] = "",
    start_time: Annotated[str, Form()] = "",
    reason: Annotated[str, Form()] = "",
) -> dict[str, str | int | None] | Response:
    """Change the doctor, date, start time and reason of a scheduled appointment (US-11); the
    patient stays the same. The rules of a booking apply, and the appointment never conflicts
    with itself: HTTP 422 with a message for each invalid field, 404 for an unknown appointment
    and 409 when it is completed or cancelled; nothing changes then."""
    try:
        appointment = update_appointment(
            db, appointment_id, doctor_id, appointment_date, start_time, reason, hospital_now()
        )
    except NotUpdatable as refused:
        raise HTTPException(status.HTTP_409_CONFLICT, refused.message) from refused
    except InvalidBooking as invalid:
        return JSONResponse(
            {"detail": INVALID_BOOKING, "errors": invalid.errors},
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        )
    if appointment is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not Found")
    return appointment_response(appointment)
