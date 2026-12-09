"""Database models. Import every model module here so Alembic autogenerate can detect it."""

from app.models.appointment import APPOINTMENT_LENGTH, Appointment, AppointmentStatus
from app.models.doctor import AvailabilityRange, Doctor, Specialisation, Weekday
from app.models.medical_record import DIAGNOSIS_MAX_LENGTH, NOTES_MAX_LENGTH, MedicalRecord
from app.models.patient import Patient
from app.models.session import StaffSession
from app.models.staff import Role, StaffAccount

__all__ = [
    "APPOINTMENT_LENGTH",
    "Appointment",
    "AppointmentStatus",
    "AvailabilityRange",
    "DIAGNOSIS_MAX_LENGTH",
    "Doctor",
    "MedicalRecord",
    "NOTES_MAX_LENGTH",
    "Patient",
    "Role",
    "Specialisation",
    "StaffAccount",
    "StaffSession",
    "Weekday",
]
