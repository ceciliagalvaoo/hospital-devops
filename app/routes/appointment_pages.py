"""Appointment pages: the appointments area with the appointment list (US-04, US-05), the
booking form (US-04) and the appointment-edit form (US-11).

Receptionists and administrators book appointments, like the API (docs/requirements.md §2.2).
The form applies the rules of app/appointments.py, so the page and the API accept exactly the
same bookings; it offers only active patients and active doctors, with each doctor's weekly
availability. The appointments area lists the appointments the account may see (US-05):
doctors only their own, receptionists and administrators all of them, with a link to book.
A doctor's scheduled appointments link to the consultation form from their date on, and the
list confirms a recorded consultation (US-07). Receptionists and administrators cancel a
scheduled appointment after a confirmation page (US-12); the list shows who cancelled each
cancelled appointment and when, in hospital time, and confirms the cancellation. They also
change the doctor, date, time and reason of a scheduled appointment (US-11) with the rules of
the API; the list confirms the change.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Form, HTTPException, Request, status
from fastapi.responses import RedirectResponse
from sqlalchemy import func, select
from starlette.responses import Response

from app.access import DbSession, require_roles
from app.appointments import (
    NOT_CANCELLABLE,
    NOT_UPDATABLE,
    RELATING_STATUSES,
    InvalidBooking,
    NotCancellable,
    NotUpdatable,
    appointments_for,
    cancel_appointment,
    create_appointment,
    doctor_profile_of,
    hospital_now,
    hospital_time,
    update_appointment,
    validate_booking,
)
from app.models import (
    Appointment,
    AppointmentStatus,
    Doctor,
    Patient,
    Role,
    StaffAccount,
    Weekday,
)
from app.templating import render

router = APIRouter(include_in_schema=False)

Scheduler = Annotated[StaffAccount, Depends(require_roles(Role.RECEPTIONIST, Role.ADMINISTRATOR))]
AreaAccount = Annotated[
    StaffAccount, Depends(require_roles(Role.RECEPTIONIST, Role.DOCTOR, Role.ADMINISTRATOR))
]

FIELDS = ("patient_id", "doctor_id", "appointment_date", "start_time", "reason")


@router.get("/appointments")
def appointments_area(
    request: Request,
    db: DbSession,
    account: AreaAccount,
    booked: int | None = None,
    completed: int | None = None,
    cancelled: int | None = None,
    updated: int | None = None,
) -> Response:
    is_doctor = account.role is Role.DOCTOR
    appointment = db.get(Appointment, booked) if booked and not is_doctor else None
    appointments = appointments_for(db, account)
    # A doctor opens the record of a patient with a scheduled or completed appointment (US-06).
    openable = (
        {a.patient_id for a in appointments if a.status in RELATING_STATUSES}
        if is_doctor
        else set()
    )
    context = {
        "is_doctor": is_doctor,
        "has_profile": is_doctor and doctor_profile_of(db, account) is not None,
        "appointments": appointments,
        "openable": openable,
        "booked": appointment,
        # The confirmation of a recorded consultation (US-07), only for the doctor's own.
        "completed": next((a for a in appointments if is_doctor and a.id == completed), None),
        # A doctor records the consultation of a scheduled appointment from its date on.
        "recordable": {
            a.id
            for a in appointments
            if is_doctor
            and a.status is AppointmentStatus.SCHEDULED
            and a.appointment_date <= hospital_now().date()
        },
        # Receptionists and administrators cancel scheduled appointments (US-12).
        "cancellable": {
            a.id for a in appointments if not is_doctor and a.status is AppointmentStatus.SCHEDULED
        },
        "cancelled": next((a for a in appointments if not is_doctor and a.id == cancelled), None),
        "updated": next((a for a in appointments if not is_doctor and a.id == updated), None),
        "weekday_label": lambda day: Weekday(day).label,
        "hospital_time": hospital_time,
    }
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


def _cancellation(request, account, appointment, refused=None, status_code=status.HTTP_200_OK):
    context = {
        "appointment": appointment,
        "weekday_label": Weekday(appointment.appointment_date.weekday()).label,
        "refused": refused,
    }
    return render(
        request, "appointment_cancel.html", context, account=account, status_code=status_code
    )


def _appointment_or_404(db: DbSession, appointment_id: int) -> Appointment:
    appointment = db.get(Appointment, appointment_id)
    if appointment is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not Found")
    return appointment


@router.get("/appointments/{appointment_id:int}/cancel")
def cancellation_confirmation(
    request: Request, db: DbSession, account: Scheduler, appointment_id: int
) -> Response:
    """Ask for confirmation before cancelling; explain when the appointment cannot be."""
    appointment = _appointment_or_404(db, appointment_id)
    if appointment.status is not AppointmentStatus.SCHEDULED:
        refused = NOT_CANCELLABLE[appointment.status]
        return _cancellation(request, account, appointment, refused, status.HTTP_409_CONFLICT)
    return _cancellation(request, account, appointment)


@router.post("/appointments/{appointment_id:int}/cancel")
def cancellation_submit(
    request: Request, db: DbSession, account: Scheduler, appointment_id: int
) -> Response:
    try:
        appointment = cancel_appointment(db, account, appointment_id)
    except NotCancellable as refused:
        appointment = _appointment_or_404(db, appointment_id)
        return _cancellation(
            request, account, appointment, refused.message, status.HTTP_409_CONFLICT
        )
    if appointment is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not Found")
    # Post/Redirect/Get: reloading the confirmation never submits twice.
    return RedirectResponse(f"/appointments?cancelled={appointment.id}", status.HTTP_303_SEE_OTHER)


EDIT_FIELDS = ("doctor_id", "appointment_date", "start_time", "reason")


def _edit_form(
    request, db, account, appointment, values, errors, refused=None, status_code=status.HTTP_200_OK
) -> Response:
    context = _choices(db) | {
        "appointment": appointment,
        "weekday_label": Weekday(appointment.appointment_date.weekday()).label,
        "values": values,
        "errors": errors,
        "refused": refused,
    }
    return render(
        request, "appointment_edit.html", context, account=account, status_code=status_code
    )


@router.get("/appointments/{appointment_id:int}/edit")
def edit_form(request: Request, db: DbSession, account: Scheduler, appointment_id: int) -> Response:
    """The appointment-edit form, filled with the appointment as it is; explain when it cannot
    be changed."""
    appointment = _appointment_or_404(db, appointment_id)
    if appointment.status is not AppointmentStatus.SCHEDULED:
        refused = NOT_UPDATABLE[appointment.status]
        return _edit_form(
            request, db, account, appointment, {}, {}, refused, status.HTTP_409_CONFLICT
        )
    values = {
        "doctor_id": str(appointment.doctor_id),
        "appointment_date": appointment.appointment_date.isoformat(),
        "start_time": appointment.start_time.isoformat("minutes"),
        "reason": appointment.reason,
    }
    return _edit_form(request, db, account, appointment, values, {})


@router.post("/appointments/{appointment_id:int}/edit")
def edit_submit(
    request: Request,
    db: DbSession,
    account: Scheduler,
    appointment_id: int,
    doctor_id: Annotated[str, Form()] = "",
    appointment_date: Annotated[str, Form()] = "",
    start_time: Annotated[str, Form()] = "",
    reason: Annotated[str, Form()] = "",
) -> Response:
    submitted = (doctor_id, appointment_date, start_time, reason)
    try:
        appointment = update_appointment(db, appointment_id, *submitted, hospital_now())
    except NotUpdatable as refused:
        appointment = _appointment_or_404(db, appointment_id)
        return _edit_form(
            request, db, account, appointment, {}, {}, refused.message, status.HTTP_409_CONFLICT
        )
    except InvalidBooking as invalid:
        values = dict(zip(EDIT_FIELDS, submitted, strict=True))
        appointment = _appointment_or_404(db, appointment_id)
        return _edit_form(
            request,
            db,
            account,
            appointment,
            values,
            invalid.errors,
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        )
    if appointment is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not Found")
    # Post/Redirect/Get: reloading the confirmation never submits twice.
    return RedirectResponse(f"/appointments?updated={appointment.id}", status.HTTP_303_SEE_OTHER)
