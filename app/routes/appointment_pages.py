"""Appointment pages: the appointments area and the booking form (US-04).

Receptionists and administrators book appointments, like the API (docs/requirements.md §2.2).
The form applies the rules of app/appointments.py, so the page and the API accept exactly the
same bookings; it offers only active patients and active doctors, with each doctor's weekly
availability. Doctors open the appointments area too: their own list arrives with US-05, so
until then they see the area's placeholder.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Form, Request, status
from fastapi.responses import RedirectResponse
from sqlalchemy import func, select
from starlette.responses import Response

from app.access import DbSession, require_roles
from app.appointments import InvalidBooking, create_appointment, hospital_now, validate_booking
from app.models import Appointment, Doctor, Patient, Role, StaffAccount, Weekday
from app.navigation import AREAS
from app.templating import render

router = APIRouter(include_in_schema=False)

Scheduler = Annotated[StaffAccount, Depends(require_roles(Role.RECEPTIONIST, Role.ADMINISTRATOR))]
AreaAccount = Annotated[
    StaffAccount, Depends(require_roles(Role.RECEPTIONIST, Role.DOCTOR, Role.ADMINISTRATOR))
]

APPOINTMENTS_AREA = next(area for area in AREAS if area.path == "/appointments")
FIELDS = ("patient_id", "doctor_id", "appointment_date", "start_time", "reason")


@router.get("/appointments")
def appointments_area(
    request: Request, db: DbSession, account: AreaAccount, booked: int | None = None
) -> Response:
    if account.role is Role.DOCTOR:  # the doctor's own list is US-05
        return render(request, "area.html", {"area": APPOINTMENTS_AREA}, account=account)
    appointment = db.get(Appointment, booked) if booked else None
    context = {"booked": appointment, "weekday_label": lambda day: Weekday(day).label}
    return render(request, "appointments.html", context, account=account)


def _choices(db: DbSession) -> dict:
    """The active patients and doctors the form offers, by name, with each doctor's ranges."""
    patients = db.scalars(
        select(Patient).where(Patient.is_active).order_by(func.lower(Patient.full_name), Patient.id)
    ).all()
    doctors = db.scalars(
        select(Doctor).where(Doctor.is_active).order_by(func.lower(Doctor.full_name), Doctor.id)
    ).all()
    return {
        "patients": [(p.id, f"{p.full_name} ({p.record_number})") for p in patients],
        "doctors": [(d.id, f"{d.full_name} ({d.specialisation.label})") for d in doctors],
        "availability": [
            (
                d.full_name,
                [
                    f"{Weekday(r.weekday).label} {r.start_time:%H:%M}–{r.end_time:%H:%M}"
                    for r in d.availability
                ],
            )
            for d in doctors
        ],
    }


def _form(request, db, account, values, errors, status_code=status.HTTP_200_OK) -> Response:
    context = _choices(db) | {"values": values, "errors": errors}
    return render(
        request, "appointment_form.html", context, account=account, status_code=status_code
    )


@router.get("/appointments/new")
def booking_form(request: Request, db: DbSession, account: Scheduler) -> Response:
    return _form(request, db, account, {}, {})


@router.post("/appointments/new")
def booking_submit(
    request: Request,
    db: DbSession,
    account: Scheduler,
    patient_id: Annotated[str, Form()] = "",
    doctor_id: Annotated[str, Form()] = "",
    appointment_date: Annotated[str, Form()] = "",
    start_time: Annotated[str, Form()] = "",
    reason: Annotated[str, Form()] = "",
) -> Response:
    submitted = (patient_id, doctor_id, appointment_date, start_time, reason)
    try:
        details = validate_booking(db, *submitted, now=hospital_now())
        appointment = create_appointment(db, details)
    except InvalidBooking as invalid:
        values = dict(zip(FIELDS, submitted, strict=True))
        return _form(
            request, db, account, values, invalid.errors, status.HTTP_422_UNPROCESSABLE_CONTENT
        )
    # Post/Redirect/Get: reloading the confirmation never books the slot twice.
    return RedirectResponse(f"/appointments?booked={appointment.id}", status.HTTP_303_SEE_OTHER)
