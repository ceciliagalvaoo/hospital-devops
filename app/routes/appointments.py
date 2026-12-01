"""JSON API for appointments: booking (US-04) and the appointment list (US-05).

Receptionists and administrators book appointments, following the RBAC matrix
(docs/requirements.md §2.2); doctors receive HTTP 403. Every role reads appointments: doctors
only their own, and HTTP 403 for an appointment of another doctor (§2.4).
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Form, HTTPException, status
from fastapi.responses import JSONResponse
from starlette.responses import Response

from app.access import DbSession, require_roles
from app.appointments import (
    InvalidBooking,
    NotYourAppointment,
    appointments_for,
    create_appointment,
    hospital_now,
    validate_booking,
    visible_appointment,
)
from app.models import Appointment, Role, StaffAccount

router = APIRouter(prefix="/api/appointments", tags=["appointments"])

INVALID_BOOKING = "Invalid appointment data."

Scheduler = Annotated[StaffAccount, Depends(require_roles(Role.RECEPTIONIST, Role.ADMINISTRATOR))]
Reader = Annotated[
    StaffAccount, Depends(require_roles(Role.RECEPTIONIST, Role.DOCTOR, Role.ADMINISTRATOR))
]
NOT_YOUR_APPOINTMENT = "This appointment belongs to another doctor."


def appointment_response(appointment: Appointment) -> dict[str, str | int]:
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
) -> dict[str, str | int] | Response:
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
def list_appointments(db: DbSession, account: Reader) -> list[dict[str, str | int]]:
    """The appointments the account may see, by date and time: a doctor's own only."""
    return [appointment_response(item) for item in appointments_for(db, account)]


@router.get("/{appointment_id}")
def read_appointment(db: DbSession, account: Reader, appointment_id: int) -> dict[str, str | int]:
    """One appointment; HTTP 403 when a doctor asks for another doctor's, 404 when unknown."""
    try:
        appointment = visible_appointment(db, account, appointment_id)
    except NotYourAppointment as refused:
        raise HTTPException(status.HTTP_403_FORBIDDEN, NOT_YOUR_APPOINTMENT) from refused
    if appointment is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not Found")
    return appointment_response(appointment)
