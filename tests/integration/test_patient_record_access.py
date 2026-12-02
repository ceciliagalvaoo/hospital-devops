"""Integration tests for opening a patient's record (T-06.1): the doctor-patient relationship.
Synthetic data only. The authorisation tests of US-06 are T-06.3 (#106).
"""

from datetime import date, time

import pytest
from fastapi.testclient import TestClient

from app.access import NOT_AUTHENTICATED
from app.appointments import NotYourPatient, has_appointment_with, patient_for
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
from app.routes.patients import NOT_YOUR_PATIENT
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


def log_in(client, login: str) -> None:
    data = {"login": login, "password": PASSWORD}
    assert client.post("/auth/login", data=data, headers=csrf_headers(client)).status_code == 200


def make_doctor(db_session, login: str) -> Doctor:
    doctor = Doctor(
        account=account(db_session, login, Role.DOCTOR),
        full_name="Dr Synthetic",
        specialisation=Specialisation.CARDIOLOGY,
    )
    db_session.add(doctor)
    db_session.commit()
    return doctor


def make_patient(db_session, name: str) -> Patient:
    patient = Patient(
        full_name=name, date_of_birth=date(1990, 5, 17), phone="+351 910 000 000", email=None
    )
    db_session.add(patient)
    db_session.commit()
    return patient


def book(db_session, doctor, patient, status=AppointmentStatus.SCHEDULED, start=time(9)):
    db_session.add(
        Appointment(
            doctor=doctor,
            patient=patient,
            appointment_date=date(2027, 3, 1),
            start_time=start,
            reason="Synthetic reason",
            status=status,
        )
    )
    db_session.commit()


@pytest.fixture
def doctor(db_session) -> Doctor:
    return make_doctor(db_session, "synthetic.doctor")


@pytest.fixture
def patient(db_session) -> Patient:
    return make_patient(db_session, "Synthetic Patient")


@pytest.mark.parametrize("status", [AppointmentStatus.SCHEDULED, AppointmentStatus.COMPLETED])
def test_a_scheduled_or_completed_appointment_relates_the_doctor_to_the_patient(
    db_session, doctor, patient, status
):
    book(db_session, doctor, patient, status)

    assert has_appointment_with(db_session, doctor.id, patient.id)
    assert patient_for(db_session, doctor.account, patient.id) is patient


def test_a_cancelled_appointment_does_not_relate_them(db_session, doctor, patient):
    book(db_session, doctor, patient, AppointmentStatus.CANCELLED)

    assert not has_appointment_with(db_session, doctor.id, patient.id)
    with pytest.raises(NotYourPatient):
        patient_for(db_session, doctor.account, patient.id)


def test_another_doctors_appointment_does_not_relate_them(db_session, doctor, patient):
    other = make_doctor(db_session, "synthetic.doctor.other")
    book(db_session, other, patient)

    with pytest.raises(NotYourPatient):
        patient_for(db_session, doctor.account, patient.id)


def test_a_doctor_account_without_a_profile_opens_no_record(db_session, doctor, patient):
    book(db_session, doctor, patient)
    unlinked = account(db_session, "synthetic.doctor.unlinked", Role.DOCTOR)

    with pytest.raises(NotYourPatient):
        patient_for(db_session, unlinked, patient.id)


@pytest.mark.parametrize("role", [Role.RECEPTIONIST, Role.ADMINISTRATOR])
def test_staff_open_any_record_and_unknown_ones_are_none(db_session, patient, role):
    staff = account(db_session, f"synthetic.{role.value}", role)

    assert patient_for(db_session, staff, patient.id) is patient
    assert patient_for(db_session, staff, 999999) is None


def test_the_api_returns_the_record_to_a_related_doctor(client, db_session, doctor, patient):
    book(db_session, doctor, patient)
    log_in(client, "synthetic.doctor")

    response = client.get(f"/api/patients/{patient.id}")

    assert response.status_code == 200
    assert response.json() == {
        "record_number": patient.record_number,
        "full_name": "Synthetic Patient",
        "date_of_birth": "1990-05-17",
        "phone": "+351 910 000 000",
        "email": None,
        "is_active": True,
    }


@pytest.mark.parametrize("case", ["unrelated", "unknown"])
def test_the_api_refuses_a_doctor_without_a_relationship_even_for_unknown_ids(
    client, db_session, doctor, patient, case
):
    unrelated = make_patient(db_session, "Another Synthetic Patient")
    book(db_session, doctor, patient)
    log_in(client, "synthetic.doctor")
    target = unrelated.id if case == "unrelated" else 999999

    response = client.get(f"/api/patients/{target}")

    assert (response.status_code, response.json()) == (403, {"detail": NOT_YOUR_PATIENT})


def test_staff_receive_404_for_an_unknown_record(client, db_session):
    account(db_session, "synthetic.receptionist", Role.RECEPTIONIST)
    log_in(client, "synthetic.receptionist")

    assert client.get("/api/patients/999999").status_code == 404


def test_records_need_a_session(client, patient):
    response = client.get(f"/api/patients/{patient.id}")

    assert (response.status_code, response.json()) == (401, {"detail": NOT_AUTHENTICATED})
