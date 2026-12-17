"""JSON API for doctor profiles: registration (US-02), updates (US-13) and deactivation (US-16).

Administrators only, following the RBAC matrix (docs/requirements.md §2.2); receptionists and
doctors receive HTTP 403.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Form, HTTPException, status
from fastapi.responses import JSONResponse
from starlette.responses import Response

from app.access import DbSession, require_roles
from app.doctors import (
    InvalidDoctor,
    deactivate_doctor,
    register_doctor,
    update_doctor,
    validate_doctor,
    validate_doctor_update,
)
from app.models import Doctor, Role, StaffAccount

router = APIRouter(prefix="/api/doctors", tags=["doctors"])

INVALID_DOCTOR = "Invalid doctor data."

Administrator = Annotated[StaffAccount, Depends(require_roles(Role.ADMINISTRATOR))]


def doctor_response(doctor: Doctor) -> dict:
    return {
        "id": doctor.id,
        "login": doctor.account.login,
        "full_name": doctor.full_name,
        "specialisation": doctor.specialisation.value,
        "is_active": doctor.is_active,
        "availability": [
            {
                "weekday": r.weekday,
                "start": r.start_time.strftime("%H:%M"),
                "end": r.end_time.strftime("%H:%M"),
            }
            for r in doctor.availability
        ],
    }


@router.post("", status_code=status.HTTP_201_CREATED, response_model=None)
def register(
    db: DbSession,
    account: Administrator,
    staff_account_id: Annotated[str, Form()] = "",
    full_name: Annotated[str, Form()] = "",
    specialisation: Annotated[str, Form()] = "",
    weekday: Annotated[list[str] | None, Form()] = None,
    start_time: Annotated[list[str] | None, Form()] = None,
    end_time: Annotated[list[str] | None, Form()] = None,
) -> dict | Response:
    """Register a doctor profile. The availability is sent as repeated ``weekday``
    (0 = Monday), ``start_time`` and ``end_time`` fields, one of each per range. Invalid data
    returns HTTP 422 with a message for each field or range."""
    try:
        details = validate_doctor(
            db,
            staff_account_id,
            full_name,
            specialisation,
            weekday or [],
            start_time or [],
            end_time or [],
        )
    except InvalidDoctor as invalid:
        return JSONResponse(
            {"detail": INVALID_DOCTOR, "errors": invalid.errors},
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        )
    return doctor_response(register_doctor(db, details))


@router.post("/{doctor_id}", response_model=None)
def update(
    db: DbSession,
    account: Administrator,
    doctor_id: int,
    full_name: Annotated[str, Form()] = "",
    specialisation: Annotated[str, Form()] = "",
    weekday: Annotated[list[str] | None, Form()] = None,
    start_time: Annotated[list[str] | None, Form()] = None,
    end_time: Annotated[list[str] | None, Form()] = None,
) -> dict | Response:
    """Update a doctor's name, specialisation and weekly availability, which replaces the
    previous ranges; the staff account and the status do not change. Invalid data returns
    HTTP 422 and changes nothing; an unknown doctor returns HTTP 404."""
    doctor = db.get(Doctor, doctor_id)
    if doctor is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not Found")
    try:
        changes = validate_doctor_update(
            full_name, specialisation, weekday or [], start_time or [], end_time or []
        )
    except InvalidDoctor as invalid:
        return JSONResponse(
            {"detail": INVALID_DOCTOR, "errors": invalid.errors},
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        )
    return doctor_response(update_doctor(db, doctor, changes))


@router.post("/{doctor_id}/deactivate", response_model=None)
def deactivate(db: DbSession, account: Administrator, doctor_id: int) -> dict:
    """Deactivate a doctor: the profile and every appointment are kept, and new bookings with
    the doctor are refused. HTTP 200 with the doctor, also when already inactive; HTTP 404 for
    an unknown doctor."""
    doctor = db.get(Doctor, doctor_id)
    if doctor is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not Found")
    return doctor_response(deactivate_doctor(db, doctor))
