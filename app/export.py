"""CSV export of a doctor's consultations (US-18).

Decisions of the Product Owner for US-18 (2026-12-20):
- A doctor exports one row per medical record they wrote themselves (US-07), never the records
  of other doctors, although the history shows those (US-08): the export takes the doctor's own
  clinical work out of the application, and shares the least clinical data to do so.
- The rows identify the patient by record number, name and date of birth. Contact details (phone
  and e-mail) are left out: they are not needed to analyse consultations (data minimisation).
- Receptionists and administrators never export (docs/requirements.md §2.2, §2.3).

Every exported patient is one of the doctor's own patients by the rule of US-06: a record
belongs to a completed appointment of the same patient and doctor (a composite foreign key,
app/models/medical_record.py), and a completed appointment relates them (app/appointments.py).
A deactivated patient's rows are still exported, since the records are kept (US-17).

The file is UTF-8 with a byte order mark, so that spreadsheets on Windows read accented names
correctly, and is downloaded as consultations-<date>.csv, the hospital's date of the export.

A text value that a spreadsheet could read as a formula is neutralised (OWASP, CSV injection):
when it begins, after any spaces, with =, +, -, @, a tab or a carriage return, a single quote is
put in front of it, so that the spreadsheet shows it as text.
"""

import csv
import io
from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload

from app.appointments import doctor_profile_of
from app.models import MedicalRecord, StaffAccount

# The documented columns, in order (docs/architecture.md, US-18).
COLUMNS = (
    "record_number",
    "patient_name",
    "date_of_birth",
    "visit_date",
    "appointment_date",
    "appointment_time",
    "reason",
    "diagnosis",
    "notes",
)

FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def neutralise(value: str) -> str:
    """The value as text a spreadsheet does not evaluate: a quote before a formula character."""
    if value.lstrip(" ").startswith(FORMULA_PREFIXES):
        return "'" + value
    return value


def consultation_count(db: Session, account: StaffAccount) -> int:
    """How many medical records the doctor wrote; 0 for an account without a doctor profile."""
    profile = doctor_profile_of(db, account)
    if profile is None:
        return 0
    return db.scalar(
        select(func.count()).select_from(MedicalRecord).where(MedicalRecord.doctor_id == profile.id)
    )


def export_filename(day: date) -> str:
    return f"consultations-{day.isoformat()}.csv"


def own_consultations(db: Session, account: StaffAccount) -> list[MedicalRecord]:
    """The medical records the doctor wrote, oldest visit first; none for an account without a
    doctor profile."""
    profile = doctor_profile_of(db, account)
    if profile is None:
        return []
    return list(
        db.scalars(
            select(MedicalRecord)
            .options(joinedload(MedicalRecord.patient), joinedload(MedicalRecord.appointment))
            .where(MedicalRecord.doctor_id == profile.id)
            .order_by(MedicalRecord.visit_date, MedicalRecord.created_at, MedicalRecord.id)
        )
    )


def consultations_csv(db: Session, account: StaffAccount) -> str:
    """The doctor's consultations as CSV text: a header row with COLUMNS, then one row per
    record; the free-text values are neutralised."""
    output = io.StringIO()
    writer = csv.writer(output, lineterminator="\r\n")
    writer.writerow(COLUMNS)
    for record in own_consultations(db, account):
        writer.writerow(
            (
                record.patient.record_number,
                neutralise(record.patient.full_name),
                record.patient.date_of_birth.isoformat(),
                record.visit_date.isoformat(),
                record.appointment.appointment_date.isoformat(),
                record.appointment.start_time.strftime("%H:%M"),
                neutralise(record.appointment.reason),
                neutralise(record.diagnosis),
                neutralise(record.notes),
            )
        )
    return output.getvalue()
