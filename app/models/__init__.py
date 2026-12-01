"""Database models. Import every model module here so Alembic autogenerate can detect it."""

from app.models.appointment import APPOINTMENT_LENGTH, Appointment, AppointmentStatus
from app.models.doctor import AvailabilityRange, Doctor, Specialisation, Weekday
from app.models.patient import Patient
from app.models.session import StaffSession
from app.models.staff import Role, StaffAccount

__all__ = [
    "APPOINTMENT_LENGTH",
    "Appointment",
    "AppointmentStatus",
    "AvailabilityRange",
    "Doctor",
    "Patient",
    "Role",
    "Specialisation",
    "StaffAccount",
    "StaffSession",
    "Weekday",
]
