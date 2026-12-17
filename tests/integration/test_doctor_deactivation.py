"""Integration tests for doctor deactivation through the API (T-16.1). Synthetic data only.

The acceptance and access tests of US-16, over the API and the pages, are T-16.3 (#69) and
T-16.4 (#70).
"""

from datetime import date, time

import pytest
from fastapi.testclient import TestClient

from app.access import NOT_AUTHENTICATED, NOT_PERMITTED
from app.db import get_session
from app.main import app
from app.models import (
    Appointment,
    AppointmentStatus,
    AvailabilityRange,
    Doctor,
    Patient,
    Role,
    Specialisation,
    StaffAccount,
    Weekday,
)
from tests.csrf import csrf_headers

PASSWORD = "synthetic-password"


@pytest.fixture
def client(db_session):
    app.dependency_overrides[get_session] = lambda: db_session
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.pop(get_session, None)


def account(db_session, login: str, role: Role) -> StaffAccount:
    staff = StaffAccount(login=login, role=role)
    staff.set_password(PASSWORD)
    db_session.add(staff)
    db_session.commit()
    return staff


@pytest.fixture
def doctor(db_session) -> Doctor:
    profile = Doctor(
        account=account(db_session, "synthetic.doctor", Role.DOCTOR),
        full_name="Dr Synthetic",
        specialisation=Specialisation.CARDIOLOGY,
    )
    profile.availability = [
        AvailabilityRange(weekday=Weekday.MONDAY, start_time=time(8), end_time=time(12))
    ]
    db_session.add(profile)
    db_session.commit()
    return profile


@pytest.fixture
def appointment(db_session, doctor) -> Appointment:
    patient = Patient(full_name="Synthetic Patient", date_of_birth=date(1990, 5, 17))
    booked = Appointment(
        patient=patient,
        doctor=doctor,
        appointment_date=date(2030, 1, 7),  # a Monday
        start_time=time(9),
        reason="Synthetic check-up",
    )
    db_session.add(booked)
    db_session.commit()
    return booked


def log_in(client, login: str) -> None:
    data = {"login": login, "password": PASSWORD}
    assert client.post("/auth/login", data=data, headers=csrf_headers(client)).status_code == 200


def deactivate(client, doctor_id: int):
    return client.post(f"/api/doctors/{doctor_id}/deactivate", headers=csrf_headers(client))


def is_active(db_session, doctor: Doctor) -> bool:
    db_session.expire_all()
    return doctor.is_active


def test_administrators_deactivate_a_doctor_and_everything_else_is_kept(
    client, db_session, doctor, appointment
):
    log_in(client, account(db_session, "synthetic.administrator", Role.ADMINISTRATOR).login)

    response = deactivate(client, doctor.id)

    assert response.status_code == 200
    assert response.json() == {
        "id": doctor.id,
        "login": "synthetic.doctor",
        "full_name": "Dr Synthetic",
        "specialisation": "cardiology",
        "is_active": False,
        "availability": [{"weekday": 0, "start": "08:00", "end": "12:00"}],
    }
    assert not is_active(db_session, doctor)
    # The appointment and the doctor's account are untouched.
    assert db_session.get(Appointment, appointment.id).status is AppointmentStatus.SCHEDULED
    assert doctor.account.is_active


def test_deactivating_an_inactive_doctor_changes_nothing(client, db_session, doctor):
    log_in(client, account(db_session, "synthetic.administrator", Role.ADMINISTRATOR).login)
    assert deactivate(client, doctor.id).status_code == 200

    again = deactivate(client, doctor.id)

    assert (again.status_code, again.json()["is_active"]) == (200, False)


def test_an_unknown_doctor_is_not_found(client, db_session, doctor):
    log_in(client, account(db_session, "synthetic.administrator", Role.ADMINISTRATOR).login)

    assert deactivate(client, doctor.id + 1000).status_code == 404
    assert is_active(db_session, doctor)


@pytest.mark.parametrize("role", [Role.RECEPTIONIST, Role.DOCTOR])
def test_other_roles_cannot_deactivate_a_doctor(client, db_session, doctor, role):
    log_in(client, account(db_session, f"synthetic.{role.value}.other", role).login)

    response = deactivate(client, doctor.id)

    assert (response.status_code, response.json()["detail"]) == (403, NOT_PERMITTED)
    assert is_active(db_session, doctor)


def test_deactivation_needs_a_session(client, db_session, doctor):
    response = deactivate(client, doctor.id)

    assert (response.status_code, response.json()["detail"]) == (401, NOT_AUTHENTICATED)
    assert is_active(db_session, doctor)
