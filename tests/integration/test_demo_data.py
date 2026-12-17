"""The synthetic demo dataset of US-25 (T-25.1), loaded into the test database."""

from datetime import date, timedelta

import pytest
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app import demo_data
from app.db import get_engine
from app.models import (
    Appointment,
    AppointmentStatus,
    AvailabilityRange,
    Doctor,
    MedicalRecord,
    Patient,
    Role,
    StaffAccount,
)

PASSWORD = "synthetic-demo-password"
TODAY = date(2026, 12, 17)  # a Thursday


@pytest.fixture
def loaded(db_session):
    summary = demo_data.load_demo_dataset(db_session, PASSWORD, TODAY)
    db_session.flush()
    return db_session, summary


def _fingerprint(session) -> list[tuple]:
    rows = session.execute(
        select(
            Patient.full_name,
            Doctor.full_name,
            Appointment.appointment_date,
            Appointment.start_time,
            Appointment.status,
        )
        .join(Patient, Patient.id == Appointment.patient_id)
        .join(Doctor, Doctor.id == Appointment.doctor_id)
        .order_by(Appointment.id)
    )
    return [tuple(row) for row in rows]


def test_the_dataset_has_the_documented_size(loaded):
    session, summary = loaded
    working_days = 5 * (demo_data.WEEKS_BEFORE + demo_data.WEEKS_AHEAD)

    assert summary.staff_accounts == 20  # one account per concurrent user of NFR-01
    assert summary.patients == session.scalar(select(func.count(Patient.id))) == 600
    assert summary.doctors == session.scalar(select(func.count(Doctor.id))) == 15
    assert summary.appointments == working_days * 15 * demo_data.APPOINTMENTS_PER_DAY
    assert summary.medical_records == session.scalar(select(func.count(MedicalRecord.id)))


def test_every_demo_account_signs_in_with_the_seed_password(loaded):
    session, _ = loaded
    accounts = session.scalars(select(StaffAccount).where(StaffAccount.login.like("demo.%"))).all()

    assert sorted(a.login for a in accounts) == sorted(
        login for login, _ in demo_data.demo_logins()
    )
    assert all(a.is_active and a.check_password(PASSWORD) for a in accounts)
    doctors = {a.id for a in accounts if a.role is Role.DOCTOR}
    assert set(session.scalars(select(Doctor.staff_account_id))) == doctors


def test_the_appointments_follow_the_booking_rules(loaded):
    session, _ = loaded
    appointments = session.scalars(select(Appointment)).all()
    first = TODAY - timedelta(days=TODAY.weekday(), weeks=demo_data.WEEKS_BEFORE)

    for item in appointments:
        assert item.appointment_date.weekday() < 5  # within the doctors' availability
        assert demo_data.DAY_START <= item.start_time < demo_data.DAY_END
        assert first <= item.appointment_date < first + timedelta(weeks=12)
        if item.appointment_date >= TODAY:  # nothing ahead is completed
            assert item.status in {AppointmentStatus.SCHEDULED, AppointmentStatus.CANCELLED}
    assert any(a.appointment_date >= TODAY for a in appointments)


def test_each_completed_appointment_has_its_record(loaded):
    session, _ = loaded
    completed = session.scalars(
        select(Appointment.id).where(Appointment.status == AppointmentStatus.COMPLETED)
    ).all()
    recorded = session.scalars(select(MedicalRecord.appointment_id)).all()

    assert completed and sorted(completed) == sorted(recorded)


def test_the_dataset_is_reproducible(db_session):
    demo_data.load_demo_dataset(db_session, PASSWORD, TODAY)
    db_session.flush()
    first = _fingerprint(db_session)
    db_session.rollback()

    demo_data.load_demo_dataset(db_session, PASSWORD, TODAY)
    db_session.flush()

    assert _fingerprint(db_session) == first


def test_loading_twice_changes_nothing(loaded):
    session, _ = loaded
    before = session.scalar(select(func.count(Appointment.id)))

    assert demo_data.load_demo_dataset(session, "another-password", TODAY) is None
    assert session.scalar(select(func.count(Appointment.id))) == before


def test_no_contact_detail_could_reach_a_real_person(loaded):
    session, _ = loaded
    patients = session.scalars(select(Patient)).all()

    assert all(p.email.endswith("@example.org") for p in patients)  # reserved for examples
    assert all(p.phone.startswith("+385 1 555 ") for p in patients)


@pytest.mark.parametrize("app_env", [None, "production", "test"])
def test_main_refuses_outside_development(monkeypatch, capsys, app_env):
    if app_env is None:
        monkeypatch.delenv("APP_ENV", raising=False)
    else:
        monkeypatch.setenv("APP_ENV", app_env)
    monkeypatch.setenv("SEED_PASSWORD", PASSWORD)

    assert demo_data.main() == 1
    assert "APP_ENV=development" in capsys.readouterr().err


def test_main_refuses_without_a_password(monkeypatch, capsys):
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.delenv("SEED_PASSWORD", raising=False)

    assert demo_data.main() == 1
    assert "SEED_PASSWORD" in capsys.readouterr().err


def test_main_loads_the_configured_database_once(app_uses_test_database, monkeypatch, capsys):
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("SEED_PASSWORD", PASSWORD)
    try:
        assert demo_data.main() == 0
        assert "Loaded the demo dataset: 20 staff accounts" in capsys.readouterr().out
        assert demo_data.main() == 0
        assert "already loaded" in capsys.readouterr().out
    finally:
        _remove_the_demo_dataset()


def _remove_the_demo_dataset() -> None:
    """The command commits, so its rows, and only its rows, are removed here, children first."""
    accounts = select(StaffAccount.id).where(StaffAccount.login.like("demo.%"))
    doctors = select(Doctor.id).where(Doctor.staff_account_id.in_(accounts))
    with Session(get_engine()) as session:
        session.execute(delete(MedicalRecord).where(MedicalRecord.doctor_id.in_(doctors)))
        session.execute(delete(Appointment).where(Appointment.doctor_id.in_(doctors)))
        session.execute(delete(AvailabilityRange).where(AvailabilityRange.doctor_id.in_(doctors)))
        session.execute(delete(Doctor).where(Doctor.id.in_(doctors)))
        session.execute(delete(Patient).where(Patient.email.like("demo.patient.%@example.org")))
        session.execute(delete(StaffAccount).where(StaffAccount.id.in_(accounts)))
        session.commit()
