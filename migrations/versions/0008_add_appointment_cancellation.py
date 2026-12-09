"""Record who cancelled an appointment and when.

Cancelling an appointment (US-12) keeps it with the status "cancelled" and releases its slot.
The Product Owner decided on 2026-12-09 that the hospital also keeps who cancelled it and when:
two nullable columns, allowed only on a cancelled appointment. Appointments cancelled before
this revision keep both empty. Staff accounts are never deleted, so the reference is kept.

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-09
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "appointments", sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.add_column("appointments", sa.Column("cancelled_by_id", sa.Integer(), nullable=True))
    op.create_foreign_key(
        op.f("fk_appointments_cancelled_by_id_staff_accounts"),
        "appointments",
        "staff_accounts",
        ["cancelled_by_id"],
        ["id"],
        ondelete="RESTRICT",
    )
    op.create_index(op.f("ix_appointments_cancelled_by_id"), "appointments", ["cancelled_by_id"])
    op.create_check_constraint(
        op.f("ck_appointments_cancellation_only_when_cancelled"),
        "appointments",
        "status = 'cancelled' OR (cancelled_at IS NULL AND cancelled_by_id IS NULL)",
    )


def downgrade() -> None:
    op.drop_constraint(
        op.f("ck_appointments_cancellation_only_when_cancelled"), "appointments", type_="check"
    )
    op.drop_index(op.f("ix_appointments_cancelled_by_id"), table_name="appointments")
    op.drop_constraint(
        op.f("fk_appointments_cancelled_by_id_staff_accounts"), "appointments", type_="foreignkey"
    )
    op.drop_column("appointments", "cancelled_by_id")
    op.drop_column("appointments", "cancelled_at")
