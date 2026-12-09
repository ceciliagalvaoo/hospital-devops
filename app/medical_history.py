"""Medical history of a patient (US-08): the medical records a doctor may read.

Decisions of the Product Owner for US-08 (2026-12-09):
- A doctor authorised for a patient reads every medical record of the patient, also those written
  by other doctors, each with its author: the history serves informed clinical decisions, and the
  RBAC matrix restricts the patient, not the author of a record (docs/requirements.md §2.2).
- The history is chronological, from the oldest visit to the most recent; records of the same
  visit date follow the order in which they were saved.

A doctor is authorised for a patient by a scheduled or completed appointment with them, the rule
of US-06 (app/appointments.py); otherwise, and for an id that does not exist, the history is
refused with NotYourPatient. Receptionists and administrators never read medical histories, which
the routes enforce with the role check.
"""

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session, joinedload

from app.appointments import NotYourPatient, doctor_profile_of, has_appointment_with
from app.models import MedicalRecord, Patient, StaffAccount


@dataclass(frozen=True)
class MedicalHistory:
    patient: Patient
    records: list[MedicalRecord]


def medical_history(db: Session, account: StaffAccount, patient_id: int) -> MedicalHistory:
    """The patient's medical records, oldest first, for a doctor authorised for the patient.

    Raises NotYourPatient for any other doctor, a doctor account without a profile, or an id that
    does not exist. Other roles have no doctor profile, so they are refused the same way, behind
    the role check of the routes."""
    profile = doctor_profile_of(db, account)
    if profile is None or not has_appointment_with(db, profile.id, patient_id):
        raise NotYourPatient(patient_id)
    patient = db.get(Patient, patient_id)  # exists: an appointment refers to it
    records = db.scalars(
        select(MedicalRecord)
        .options(joinedload(MedicalRecord.doctor))
        .where(MedicalRecord.patient_id == patient.id)
        .order_by(MedicalRecord.visit_date, MedicalRecord.created_at, MedicalRecord.id)
    ).all()
    return MedicalHistory(patient=patient, records=list(records))
