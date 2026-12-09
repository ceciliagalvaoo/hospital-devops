"""Create the medical records table.

A medical record (US-07) is the clinical outcome of one consultation: the visit date, the
diagnosis and the notes recorded by the appointment's doctor. There is at most one record per
appointment, and a composite foreign key to (id, patient_id, doctor_id) of the appointment
keeps the record's patient and doctor equal to the appointment's; the unique constraint it
needs is added to the appointments table. Records are never deleted.

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-09
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_unique_constraint(
        op.f("uq_appointments_id"), "appointments", ["id", "patient_id", "doctor_id"]
    )
    op.create_table(
        "medical_records",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("appointment_id", sa.Integer(), nullable=False),
        sa.Column("patient_id", sa.Integer(), nullable=False),
        sa.Column("doctor_id", sa.Integer(), nullable=False),
        sa.Column("visit_date", sa.Date(), nullable=False),
        sa.Column("diagnosis", sa.String(length=200), nullable=False),
        sa.Column("notes", sa.String(length=4000), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.CheckConstraint(
            "diagnosis ~ '[^[:space:]]'", name=op.f("ck_medical_records_diagnosis_not_blank")
        ),
        sa.CheckConstraint(
            "notes ~ '[^[:space:]]'", name=op.f("ck_medical_records_notes_not_blank")
        ),
        sa.ForeignKeyConstraint(
            ["appointment_id", "patient_id", "doctor_id"],
            ["appointments.id", "appointments.patient_id", "appointments.doctor_id"],
            name=op.f("fk_medical_records_appointment_id_appointments"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["doctor_id"],
            ["doctors.id"],
            name=op.f("fk_medical_records_doctor_id_doctors"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["patient_id"],
            ["patients.id"],
            name=op.f("fk_medical_records_patient_id_patients"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_medical_records")),
        sa.UniqueConstraint("appointment_id", name=op.f("uq_medical_records_appointment_id")),
    )
    op.create_index(
        op.f("ix_medical_records_doctor_id"), "medical_records", ["doctor_id"], unique=False
    )
    op.create_index(
        op.f("ix_medical_records_patient_id"), "medical_records", ["patient_id"], unique=False
    )


def downgrade() -> None:
    op.drop_index(op.f("ix_medical_records_patient_id"), table_name="medical_records")
    op.drop_index(op.f("ix_medical_records_doctor_id"), table_name="medical_records")
    op.drop_table("medical_records")
    op.drop_constraint(op.f("uq_appointments_id"), "appointments", type_="unique")
