"""JSON API for patient records: registration (US-03), search (US-09), contact updates (US-10),
opening a record (US-06), the medical history (US-08) and deactivation (US-17).

Receptionists and administrators register, search, edit and deactivate patients, following the
RBAC matrix (docs/requirements.md §2.2); doctors receive HTTP 403. Doctors open only the records
of patients with a scheduled or completed appointment with them (§2.4); only doctors read medical
histories, and only of those patients."""

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Form, HTTPException, Query, status
from fastapi.responses import JSONResponse
from starlette.responses import Response

from app.access import DbSession, require_roles
from app.appointments import NotYourPatient, patient_for
from app.medical_history import medical_history
from app.models import MedicalRecord, Patient, Role, StaffAccount
from app.patients import (
    InvalidPatient,
    InvalidSearch,
    deactivate_patient,
    register_patient,
    search_patients,
    update_contacts,
    validate_contacts,
    validate_patient,
)

router = APIRouter(prefix="/api/patients", tags=["patients"])

INVALID_PATIENT = "Invalid patient data."

PatientStaff = Annotated[
    StaffAccount, Depends(require_roles(Role.RECEPTIONIST, Role.ADMINISTRATOR))
]
RecordReader = Annotated[
    StaffAccount, Depends(require_roles(Role.RECEPTIONIST, Role.DOCTOR, Role.ADMINISTRATOR))
]
HistoryReader = Annotated[StaffAccount, Depends(require_roles(Role.DOCTOR))]
NOT_YOUR_PATIENT = "You have no appointment with this patient."


def patient_response(patient: Patient) -> dict[str, str | bool | None]:
    return {
        "record_number": patient.record_number,
        "full_name": patient.full_name,
        "date_of_birth": patient.date_of_birth.isoformat(),
        "phone": patient.phone,
        "email": patient.email,
        "is_active": patient.is_active,
    }


@router.post("", status_code=status.HTTP_201_CREATED, response_model=None)
def register(
    db: DbSession,
    account: PatientStaff,
    full_name: Annotated[str, Form()] = "",
    date_of_birth: Annotated[str, Form()] = "",
    phone: Annotated[str, Form()] = "",
    email: Annotated[str, Form()] = "",
) -> dict[str, str | bool | None] | Response:
    """Register a patient. Invalid data returns HTTP 422 with a message for each field."""
    try:
        details = validate_patient(full_name, date_of_birth, phone, email, today=date.today())
    except InvalidPatient as invalid:
        return JSONResponse(
            {"detail": INVALID_PATIENT, "errors": invalid.errors},
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        )
    return patient_response(register_patient(db, details))


@router.get("", response_model=None)
def search(
    db: DbSession, account: PatientStaff, q: Annotated[str, Query()] = ""
) -> dict | Response:
    """Search by record number (P-000042) or by words of the name. An empty or too short
    query returns HTTP 422 with the message to show."""
    try:
        result = search_patients(db, q)
    except InvalidSearch as invalid:
        return JSONResponse(
            {"detail": invalid.message}, status_code=status.HTTP_422_UNPROCESSABLE_CONTENT
        )
    return {"patients": [patient_response(p) for p in result.patients], "more": result.more}


@router.post("/{patient_id}/contacts", response_model=None)
def update_patient_contacts(
    db: DbSession,
    account: PatientStaff,
    patient_id: int,
    phone: Annotated[str, Form()] = "",
    email: Annotated[str, Form()] = "",
) -> dict[str, str | bool | None] | Response:
    """Replace the phone and e-mail of a patient; a blank field removes that contact. Invalid
    data returns HTTP 422 with a message for each field and changes nothing."""
    patient = db.get(Patient, patient_id)
    if patient is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not Found")
    try:
        contacts = validate_contacts(phone, email)
    except InvalidPatient as invalid:
        return JSONResponse(
            {"detail": INVALID_PATIENT, "errors": invalid.errors},
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
        )
    return patient_response(update_contacts(db, patient, contacts))


@router.post("/{patient_id}/deactivate")
def deactivate(
    db: DbSession, account: PatientStaff, patient_id: int
) -> dict[str, str | bool | None]:
    """Deactivate a patient: the record, the appointments and the medical records are kept, and
    new bookings for the patient are refused. HTTP 200 with the record, also when already
    inactive; HTTP 404 for an unknown patient."""
    patient = db.get(Patient, patient_id)
    if patient is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not Found")
    return patient_response(deactivate_patient(db, patient))


@router.get("/{patient_id}")
def open_record(
    db: DbSession, account: RecordReader, patient_id: int
) -> dict[str, str | bool | None]:
    """A patient's record. A doctor without a scheduled or completed appointment with the patient
    receives HTTP 403, also for an id that does not exist; staff receive HTTP 404 for it."""
    try:
        patient = patient_for(db, account, patient_id)
    except NotYourPatient as refused:
        raise HTTPException(status.HTTP_403_FORBIDDEN, NOT_YOUR_PATIENT) from refused
    if patient is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not Found")
    return patient_response(patient)


def record_response(record: MedicalRecord) -> dict[str, object]:
    return {
        "id": record.id,
        "appointment_id": record.appointment_id,
        "visit_date": record.visit_date.isoformat(),
        "doctor": {
            "id": record.doctor.id,
            "full_name": record.doctor.full_name,
            "specialisation": record.doctor.specialisation.value,
        },
        "diagnosis": record.diagnosis,
        "notes": record.notes,
        "recorded_at": record.created_at.isoformat(),
    }


@router.get("/{patient_id}/medical-history")
def read_medical_history(
    db: DbSession, account: HistoryReader, patient_id: int
) -> dict[str, object]:
    """The patient's medical records, oldest first, with the doctor who wrote each (US-08).
    Receptionists and administrators receive HTTP 403; so does a doctor without a scheduled or
    completed appointment with the patient, also for an id that does not exist."""
    try:
        history = medical_history(db, account, patient_id)
    except NotYourPatient as refused:
        raise HTTPException(status.HTTP_403_FORBIDDEN, NOT_YOUR_PATIENT) from refused
    return {
        "patient": patient_response(history.patient),
        "records": [record_response(record) for record in history.records],
    }
