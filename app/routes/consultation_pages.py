"""Consultation pages for doctors: the consultation form and its confirmation (US-07).

A doctor opens the form from a scheduled appointment of their own list, from the appointment's
date on. The form applies the rules of app/consultations.py, so the page and the API accept
exactly the same consultations; completing it saves the medical record and marks the
appointment completed, then returns to the appointment list with a confirmation. Another
doctor's appointment answers "Access denied" (HTTP 403), an appointment that is already
completed or cancelled explains why it cannot be recorded (HTTP 409).
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Form, HTTPException, Request, status
from fastapi.responses import RedirectResponse
from starlette.responses import Response

from app.access import DbSession, require_roles
from app.appointments import NotYourAppointment, hospital_now
from app.consultations import (
    InvalidConsultation,
    NotRecordable,
    record_consultation,
    recordable_appointment,
    validate_consultation,
)
from app.models import Appointment, Role, StaffAccount, Weekday
from app.routes.appointments import NOT_YOUR_APPOINTMENT
from app.templating import render

router = APIRouter(include_in_schema=False)

DoctorAccount = Annotated[StaffAccount, Depends(require_roles(Role.DOCTOR))]


def _appointment(db, account, appointment_id: int) -> Appointment:
    try:
        appointment = recordable_appointment(db, account, appointment_id)
    except NotYourAppointment as refused:
        raise HTTPException(status.HTTP_403_FORBIDDEN, NOT_YOUR_APPOINTMENT) from refused
    except NotRecordable as refused:
        raise HTTPException(status.HTTP_409_CONFLICT, refused.message) from refused
    if appointment is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not Found")
    return appointment


def _form(request, account, appointment, values, errors, status_code=status.HTTP_200_OK):
    context = {
        "appointment": appointment,
        "weekday_label": Weekday(appointment.appointment_date.weekday()).label,
        "values": values,
        "errors": errors,
    }
    return render(
        request, "consultation_form.html", context, account=account, status_code=status_code
    )


@router.get("/appointments/{appointment_id:int}/consultation")
def consultation_form(
    request: Request, db: DbSession, account: DoctorAccount, appointment_id: int
) -> Response:
    appointment = _appointment(db, account, appointment_id)
    values = {"visit_date": appointment.appointment_date.isoformat()}
    return _form(request, account, appointment, values, {})


@router.post("/appointments/{appointment_id:int}/consultation")
def consultation_submit(
    request: Request,
    db: DbSession,
    account: DoctorAccount,
    appointment_id: int,
    visit_date: Annotated[str, Form()] = "",
    diagnosis: Annotated[str, Form()] = "",
    notes: Annotated[str, Form()] = "",
) -> Response:
    appointment = _appointment(db, account, appointment_id)
    try:
        details = validate_consultation(
            appointment.appointment_date, visit_date, diagnosis, notes, hospital_now().date()
        )
        record_consultation(db, appointment, details)
    except InvalidConsultation as invalid:
        db.rollback()  # releases the lock on the appointment
        values = {"visit_date": visit_date, "diagnosis": diagnosis, "notes": notes}
        return _form(
            request,
            account,
            appointment,
            values,
            invalid.errors,
            status.HTTP_422_UNPROCESSABLE_CONTENT,
        )
    except NotRecordable as refused:
        raise HTTPException(status.HTTP_409_CONFLICT, refused.message) from refused
    # Post/Redirect/Get: reloading the confirmation never submits the consultation again.
    return RedirectResponse(f"/appointments?completed={appointment_id}", status.HTTP_303_SEE_OTHER)
