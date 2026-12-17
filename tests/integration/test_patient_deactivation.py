"""Integration tests for patient deactivation through the API (T-17.1). Synthetic data only.

The acceptance and access tests of US-17, over the API and the pages, are T-17.3 (#50) and
T-17.4 (#51).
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
    Doctor,
    Patient,
    Role,
    Specialisation,
    StaffAccount,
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
def patient(db_session) -> Patient:
    record = Patient(
        full_name="Synthetic Patient",
        date_of_birth=date(1990, 5, 17),
        phone="+385 1 555 0101",
        email="synthetic.patient@example.org",
    )
    db_session.add(record)
    db_session.commit()
    return record


@pytest.fixture
def appointment(db_session, patient) -> Appointment:
    doctor = Doctor(
        account=account(db_session, "synthetic.doctor", Role.DOCTOR),
        full_name="Dr Synthetic",
        specialisation=Specialisation.CARDIOLOGY,
    )
    booked = Appointment(
        patient=patient,
        doctor=doctor,
        appointment_date=date(2030, 1, 7),
        start_time=time(9),
        reason="Synthetic check-up",
    )
    db_session.add(booked)
    db_session.commit()
    return booked


def log_in(client, login: str) -> None:
    data = {"login": login, "password": PASSWORD}
    assert client.post("/auth/login", data=data, headers=csrf_headers(client)).status_code == 200


def deactivate(client, patient_id: int):
    return client.post(f"/api/patients/{patient_id}/deactivate", headers=csrf_headers(client))


def is_active(db_session, patient: Patient) -> bool:
    db_session.expire_all()
    return patient.is_active


@pytest.mark.parametrize("role", [Role.RECEPTIONIST, Role.ADMINISTRATOR], ids=str)
def test_receptionists_and_administrators_deactivate_a_patient_and_everything_else_is_kept(
    client, db_session, patient, appointment, role
):
    log_in(client, account(db_session, f"synthetic.{role.value}", role).login)

    response = deactivate(client, patient.id)

    assert response.status_code == 200
    assert response.json() == {
        "record_number": patient.record_number,
        "full_name": "Synthetic Patient",
        "date_of_birth": "1990-05-17",
        "phone": "+385 1 555 0101",
        "email": "synthetic.patient@example.org",
        "is_active": False,
    }
    assert not is_active(db_session, patient)
    assert db_session.get(Appointment, appointment.id).status is AppointmentStatus.SCHEDULED


def test_deactivating_an_inactive_patient_changes_nothing(client, db_session, patient):
    log_in(client, account(db_session, "synthetic.receptionist", Role.RECEPTIONIST).login)
    assert deactivate(client, patient.id).status_code == 200

    again = deactivate(client, patient.id)

    assert (again.status_code, again.json()["is_active"]) == (200, False)


def test_an_unknown_patient_is_not_found(client, db_session, patient):
    log_in(client, account(db_session, "synthetic.receptionist", Role.RECEPTIONIST).login)

    assert deactivate(client, patient.id + 1000).status_code == 404
    assert is_active(db_session, patient)


def test_doctors_cannot_deactivate_a_patient(client, db_session, patient, appointment):
    log_in(client, "synthetic.doctor")  # even a doctor with an appointment with the patient

    response = deactivate(client, patient.id)

    assert (response.status_code, response.json()["detail"]) == (403, NOT_PERMITTED)
    assert is_active(db_session, patient)


def test_deactivation_needs_a_session(client, db_session, patient):
    response = deactivate(client, patient.id)

    assert (response.status_code, response.json()["detail"]) == (401, NOT_AUTHENTICATED)
    assert is_active(db_session, patient)
