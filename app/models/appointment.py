import enum
from datetime import date, datetime, time, timedelta

from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    String,
    Time,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base
from app.models.doctor import Doctor
from app.models.patient import Patient
from app.models.staff import StaffAccount

# Decisions of the Product Owner for US-04 (2026-12-01): an appointment takes one 30-minute
# slot of the availability grid; the date and time are the hospital's local date and time,
# like the weekly availability; the reason is required.
APPOINTMENT_LENGTH = timedelta(minutes=30)


class AppointmentStatus(enum.StrEnum):
    """The appointment statuses of FR-06."""

    SCHEDULED = "scheduled"
    COMPLETED = "completed"
    CANCELLED = "cancelled"

    @property
    def label(self) -> str:
        return self.value.capitalize()


class Appointment(Base):
    """A booked 30-minute slot of a doctor for a patient (US-04). Appointments are never
    deleted: cancelling one keeps the record and releases the slot (US-12), and completing
    one is the consultation (US-07). The reason is administrative, not clinical. A cancelled
    appointment keeps who cancelled it and when (decision of the Product Owner, 2026-12-09);
    appointments cancelled before US-12 may have neither.

    The database refuses a second scheduled appointment for the same doctor, date and time,
    so two concurrent bookings of a slot cannot both succeed; a cancelled or completed
    appointment does not hold its slot."""

    __tablename__ = "appointments"
    __table_args__ = (
        CheckConstraint("btrim(reason) <> ''", name="reason_not_blank"),
        CheckConstraint(
            "extract(minute FROM start_time) IN (0, 30) AND extract(second FROM start_time) = 0",
            name="start_on_half_hour",
        ),
        Index(
            "uq_appointments_doctor_slot",
            "doctor_id",
            "appointment_date",
            "start_time",
            unique=True,
            postgresql_where=text("status = 'scheduled'"),
        ),
        # The target of the medical record's composite foreign key (US-07): a record's patient
        # and doctor are always those of its appointment.
        UniqueConstraint("id", "patient_id", "doctor_id"),
        # Who cancelled an appointment and when are kept only for a cancelled one (US-12).
        CheckConstraint(
            "status = 'cancelled' OR (cancelled_at IS NULL AND cancelled_by_id IS NULL)",
            name="cancellation_only_when_cancelled",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    patient_id: Mapped[int] = mapped_column(
        ForeignKey("patients.id", ondelete="RESTRICT"), index=True
    )
    doctor_id: Mapped[int] = mapped_column(
        ForeignKey("doctors.id", ondelete="RESTRICT"), index=True
    )
    appointment_date: Mapped[date] = mapped_column(Date)
    start_time: Mapped[time] = mapped_column(Time)
    reason: Mapped[str] = mapped_column(String(200))
    status: Mapped[AppointmentStatus] = mapped_column(
        Enum(
            AppointmentStatus,
            name="appointment_status",
            native_enum=False,
            create_constraint=True,
            length=20,
            values_callable=lambda values: [value.value for value in values],
        ),
        default=AppointmentStatus.SCHEDULED,
        server_default=AppointmentStatus.SCHEDULED.value,
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancelled_by_id: Mapped[int | None] = mapped_column(
        ForeignKey("staff_accounts.id", ondelete="RESTRICT"), index=True
    )

    patient: Mapped[Patient] = relationship()
    doctor: Mapped[Doctor] = relationship()
    cancelled_by: Mapped[StaffAccount | None] = relationship()

    @property
    def end_time(self) -> time:
        """The end of the slot: the start plus the fixed length of an appointment."""
        start = datetime.combine(self.appointment_date, self.start_time)
        return (start + APPOINTMENT_LENGTH).time()
