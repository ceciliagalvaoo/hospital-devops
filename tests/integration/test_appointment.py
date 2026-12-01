"""Integration tests for the appointment model and its migration (T-04.1).

Synthetic data only. The booking rules are T-04.2 (#75) and their tests T-04.5 (#78) and
T-04.8 (#81).
"""

from datetime import date, time

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

from app.models import (
    APPOINTMENT_LENGTH,
    Appointment,
    AppointmentStatus,
    Doctor,
    Patient,
    Role,
    Specialisation,
    StaffAccount,
)

DAY = date(2027, 3, 1)


def make_doctor(db_session, login: str) -> Doctor:
    account = StaffAccount(login=login, role=Role.DOCTOR)
    account.set_password("synthetic-password")
    doctor = Doctor(
        account=account, full_name="Dr Synthetic", specialisation=Specialisation.NEUROLOGY
    )
    db_session.add(doctor)
    db_session.commit()
    return doctor


@pytest.fixture
def doctor(db_session) -> Doctor:
    return make_doctor(db_session, "synthetic.doctor")


@pytest.fixture
def patient(db_session) -> Patient:
    record = Patient(full_name="Synthetic Patient", date_of_birth=date(1990, 5, 17))
    db_session.add(record)
    db_session.commit()
    return record


def book(db_session, patient, doctor, start=time(9), **fields) -> Appointment:
    appointment = Appointment(
        patient=patient,
        doctor=doctor,
        appointment_date=fields.pop("day", DAY),
        start_time=start,
        reason="Synthetic follow-up",
        **fields,
    )
    db_session.add(appointment)
    db_session.commit()
    return appointment


def insert(db_session, patient, doctor, **values):
    row = {
        "patient": patient.id,
        "doctor": doctor.id,
        "day": DAY,
        "start": "09:00",
        "reason": "Synthetic follow-up",
        "status": "scheduled",
    } | values
    db_session.execute(
        text(
            "INSERT INTO appointments (patient_id, doctor_id, appointment_date, start_time, "
            "reason, status) VALUES (:patient, :doctor, :day, :start, :reason, :status)"
        ),
        row,
    )


def test_an_appointment_is_saved_scheduled_with_its_patient_and_doctor(db_session, patient, doctor):
    book(db_session, patient, doctor, start=time(13, 30))
    db_session.expire_all()

    saved = db_session.scalars(select(Appointment)).one()
    assert (saved.patient.full_name, saved.doctor.full_name) == (
        "Synthetic Patient",
        "Dr Synthetic",
    )
    assert (saved.appointment_date, saved.start_time) == (DAY, time(13, 30))
    assert saved.end_time == time(14)  # one 30-minute slot
    assert saved.reason == "Synthetic follow-up"
    assert saved.status is AppointmentStatus.SCHEDULED
    assert saved.created_at is not None


def test_the_database_defaults_the_status_to_scheduled(db_session, patient, doctor):
    db_session.execute(
        text(
            "INSERT INTO appointments (patient_id, doctor_id, appointment_date, start_time, "
            "reason) VALUES (:patient, :doctor, :day, '10:00', 'Synthetic check-up')"
        ),
        {"patient": patient.id, "doctor": doctor.id, "day": DAY},
    )

    assert db_session.scalar(text("SELECT status FROM appointments")) == "scheduled"


def test_a_scheduled_slot_cannot_be_booked_twice_for_the_same_doctor(db_session, patient, doctor):
    book(db_session, patient, doctor)
    other_patient = Patient(full_name="Another Synthetic Patient", date_of_birth=date(1985, 1, 2))
    db_session.add(other_patient)
    db_session.commit()

    with pytest.raises(IntegrityError, match="uq_appointments_doctor_slot"):
        book(db_session, other_patient, doctor)


def test_the_same_slot_is_free_for_another_doctor_another_day_or_another_time(
    db_session, patient, doctor
):
    other = make_doctor(db_session, "synthetic.doctor.other")
    book(db_session, patient, doctor)

    book(db_session, patient, other)
    book(db_session, patient, doctor, day=date(2027, 3, 2))
    book(db_session, patient, doctor, start=time(9, 30))  # adjacent slot

    assert db_session.scalar(text("SELECT count(*) FROM appointments")) == 4


@pytest.mark.parametrize("status", [AppointmentStatus.CANCELLED, AppointmentStatus.COMPLETED])
def test_cancelled_and_completed_appointments_do_not_hold_the_slot(
    db_session, patient, doctor, status
):
    book(db_session, patient, doctor, status=status)

    book(db_session, patient, doctor)  # the slot can be booked again

    statuses = db_session.scalars(select(Appointment.status).order_by(Appointment.id)).all()
    assert statuses == [status, AppointmentStatus.SCHEDULED]


@pytest.mark.parametrize(
    ("values", "constraint"),
    [
        ({"reason": "   "}, "ck_appointments_reason_not_blank"),
        ({"start": "09:15"}, "ck_appointments_start_on_half_hour"),
        ({"start": "09:00:30"}, "ck_appointments_start_on_half_hour"),
        ({"status": "pending"}, "ck_appointments_appointment_status"),
    ],
    ids=["blank-reason", "off-grid", "seconds", "unknown-status"],
)
def test_malformed_appointments_are_rejected_by_the_database(
    db_session, patient, doctor, values, constraint
):
    with pytest.raises(IntegrityError, match=constraint):
        insert(db_session, patient, doctor, **values)


@pytest.mark.parametrize("table", ["patients", "doctors"])
def test_patients_and_doctors_with_appointments_cannot_be_deleted(
    db_session, patient, doctor, table
):
    book(db_session, patient, doctor)

    with pytest.raises(IntegrityError, match=f"fk_appointments_{table[:-1]}_id_{table}"):
        db_session.execute(
            text({"patients": "DELETE FROM patients", "doctors": "DELETE FROM doctors"}[table])
        )


def test_the_length_and_labels():
    assert APPOINTMENT_LENGTH.total_seconds() == 30 * 60
    assert [status.label for status in AppointmentStatus] == ["Scheduled", "Completed", "Cancelled"]


def test_the_partial_slot_index_of_the_model_matches_the_migration(db_session):
    # Alembic's model comparison ignores the WHERE clause of partial indexes, so it is
    # compared here: only scheduled appointments hold a slot, in the model and the database.
    definition = db_session.scalar(
        text("SELECT indexdef FROM pg_indexes WHERE indexname = 'uq_appointments_doctor_slot'")
    )
    model_index = next(
        index
        for index in Appointment.__table__.indexes
        if index.name == "uq_appointments_doctor_slot"
    )

    assert definition.startswith("CREATE UNIQUE INDEX uq_appointments_doctor_slot")
    assert "(doctor_id, appointment_date, start_time)" in definition
    assert definition.endswith("WHERE ((status)::text = 'scheduled'::text)")
    assert str(model_index.dialect_options["postgresql"]["where"]) == "status = 'scheduled'"
