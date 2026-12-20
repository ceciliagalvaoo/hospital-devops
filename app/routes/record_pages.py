"""Medical records pages for doctors: the patient's record (US-06) and the patient's medical
history (US-08).

A doctor opens the record of a patient from their appointment list, only when the patient has a
scheduled or completed appointment with them (app/appointments.py); otherwise, and for an id
that does not exist, the page answers HTTP 403. Receptionists and administrators open patient
records in the patients area instead (US-03), and never read medical histories (HTTP 403).

The history lists every medical record of the patient, also those written by other doctors, from
the oldest visit to the most recent (decisions of the Product Owner, app/medical_history.py).

The area page /records explains where the records are and offers the export: a doctor downloads
the consultations they recorded as a CSV file from /records/export.csv (US-18, app/export.py).
Receptionists and administrators are refused both with HTTP 403.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from starlette.responses import Response

from app.access import DbSession, require_roles
from app.appointments import (
    NotYourPatient,
    doctor_profile_of,
    hospital_now,
    hospital_time,
    patient_for,
)
from app.export import consultation_count, consultations_csv, export_filename
from app.medical_history import medical_history
from app.models import Appointment, Role, StaffAccount, Weekday
from app.routes.patients import NOT_YOUR_PATIENT
from app.templating import render

router = APIRouter(include_in_schema=False)

DoctorAccount = Annotated[StaffAccount, Depends(require_roles(Role.DOCTOR))]


@router.get("/records/patients/{patient_id:int}")
def patient_record(
    request: Request, db: DbSession, account: DoctorAccount, patient_id: int
) -> Response:
    try:
        patient = patient_for(db, account, patient_id)
    except NotYourPatient as refused:
        raise HTTPException(status.HTTP_403_FORBIDDEN, NOT_YOUR_PATIENT) from refused
    profile = doctor_profile_of(db, account)  # exists: the relationship needs it
    appointments = db.scalars(
        select(Appointment)
        .where(Appointment.patient_id == patient.id, Appointment.doctor_id == profile.id)
        .order_by(Appointment.appointment_date, Appointment.start_time)
    ).all()
    context = {
        "patient": patient,
        "appointments": appointments,
        "weekday_label": lambda day: Weekday(day).label,
    }
    return render(request, "record_patient.html", context, account=account)


@router.get("/records/patients/{patient_id:int}/history")
def patient_history(
    request: Request, db: DbSession, account: DoctorAccount, patient_id: int
) -> Response:
    try:
        history = medical_history(db, account, patient_id)
    except NotYourPatient as refused:
        raise HTTPException(status.HTTP_403_FORBIDDEN, NOT_YOUR_PATIENT) from refused
    context = {
        "patient": history.patient,
        "records": history.records,
        "weekday_label": lambda day: Weekday(day).label,
        "hospital_time": hospital_time,
    }
    return render(request, "record_history.html", context, account=account)


@router.get("/records")
def records_area(request: Request, db: DbSession, account: DoctorAccount) -> Response:
    context = {"count": consultation_count(db, account)}
    return render(request, "records.html", context, account=account)


@router.get("/records/export.csv")
def export_consultations(db: DbSession, account: DoctorAccount) -> Response:
    filename = export_filename(hospital_now().date())
    return Response(
        consultations_csv(db, account).encode("utf-8-sig"),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
