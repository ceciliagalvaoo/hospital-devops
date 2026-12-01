"""JSON API for appointments: booking (US-04).

Receptionists and administrators book appointments, following the RBAC matrix
(docs/requirements.md §2.2); doctors receive HTTP 403.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Form, status
from fastapi.responses import JSONResponse
from starlette.responses import Response

from app.access import DbSession, require_roles
from app.appointments import InvalidBooking, create_appointment, hospital_now, validate_booking
from app.models import Appointment, Role, StaffAccount

router = APIRouter(prefix="/api/appointments", tags=["appointments"])

INVALID_BOOKING = "Invalid appointment data."

Scheduler = Annotated[StaffAccount, Depends(require_roles(Role.RECEPTIONIST, Role.ADMINISTRATOR))]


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
