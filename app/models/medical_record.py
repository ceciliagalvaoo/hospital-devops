from datetime import date, datetime

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    String,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base
from app.models.appointment import Appointment
from app.models.doctor import Doctor
from app.models.patient import Patient

# Decisions of the Product Owner for US-07 (2026-12-09): the diagnosis and the notes are both
# required; the visit date lies between the appointment's date and today (checked when the
# consultation is recorded, #110); a saved record is never changed.
DIAGNOSIS_MAX_LENGTH = 200
NOTES_MAX_LENGTH = 4000


class MedicalRecord(Base):
    """The clinical outcome of one consultation (US-07): the visit date, the diagnosis and the
    notes that the appointment's doctor recorded when completing it.

    There is at most one record per appointment, and its patient and doctor are those of the
    appointment: a composite foreign key to (id, patient_id, doctor_id) of the appointment
    refuses any other pair, so the patient's history (US-08) can be read by patient without
    a record pointing at the wrong person. Records are never deleted or edited; patients,
    doctors and appointments with records cannot be deleted."""

    __tablename__ = "medical_records"
    __table_args__ = (
        CheckConstraint("diagnosis ~ '[^[:space:]]'", name="diagnosis_not_blank"),
        CheckConstraint("notes ~ '[^[:space:]]'", name="notes_not_blank"),
        ForeignKeyConstraint(
            ["appointment_id", "patient_id", "doctor_id"],
            ["appointments.id", "appointments.patient_id", "appointments.doctor_id"],
            name="fk_medical_records_appointment_id_appointments",
            ondelete="RESTRICT",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    appointment_id: Mapped[int] = mapped_column(unique=True)
    patient_id: Mapped[int] = mapped_column(
        ForeignKey("patients.id", ondelete="RESTRICT"), index=True
    )
    doctor_id: Mapped[int] = mapped_column(
        ForeignKey("doctors.id", ondelete="RESTRICT"), index=True
    )
    visit_date: Mapped[date] = mapped_column(Date)
    diagnosis: Mapped[str] = mapped_column(String(DIAGNOSIS_MAX_LENGTH))
    notes: Mapped[str] = mapped_column(String(NOTES_MAX_LENGTH))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    appointment: Mapped[Appointment] = relationship(
        foreign_keys=[appointment_id], overlaps="patient,doctor"
    )
    patient: Mapped[Patient] = relationship(foreign_keys=[patient_id], overlaps="appointment")
    doctor: Mapped[Doctor] = relationship(foreign_keys=[doctor_id], overlaps="appointment")
