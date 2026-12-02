"""Acceptance and authorisation tests of US-06, open a patient's record (T-06.3, #106).

Every case opens the record through both channels: the JSON API (`GET /api/patients/<id>`) and
the doctor's record page (`GET /records/patients/<id>`). Synthetic data only.
"""

from datetime import date, time

import pytest
from fastapi.testclient import TestClient

from app.access import NOT_AUTHENTICATED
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
HTML = {"Accept": "text/html"}
JSON = {"Accept": "application/json"}
CHANNELS = ["api", "page"]
REFUSAL = "You can open only the records of patients who have an appointment with you."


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
        full_name=f"Dr {login}",
        specialisation=Specialisation.CARDIOLOGY,
    )
    db_session.add(doctor)
    db_session.commit()
    return doctor


def make_patient(db_session, name: str) -> Patient:
    patient = Patient(full_name=name, date_of_birth=date(1990, 5, 17))
    db_session.add(patient)
    db_session.commit()
    return patient


def book(db_session, doctor, patient, status=AppointmentStatus.SCHEDULED, start=time(9)):
    appointment = Appointment(
        doctor=doctor,
        patient=patient,
        appointment_date=date(2027, 3, 1),
        start_time=start,
        reason="Synthetic reason",
        status=status,
    )
    db_session.add(appointment)
    db_session.commit()
    return appointment


def open_record(client, channel: str, patient_id: int):
    if channel == "api":
        return client.get(f"/api/patients/{patient_id}", headers=JSON)
    return client.get(f"/records/patients/{patient_id}", headers=HTML)


def assert_refused(response, channel: str) -> None:
    assert response.status_code == 403
    if channel == "api":
        assert response.json() == {"detail": NOT_YOUR_PATIENT}
    else:
        assert "<h1>Access denied</h1>" in response.text and REFUSAL in response.text


@pytest.fixture
def doctor(db_session) -> Doctor:
    return make_doctor(db_session, "synthetic.doctor")


@pytest.fixture
def patient(db_session) -> Patient:
    return make_patient(db_session, "Ana Synthetic")


# ---------------------------------------------------------------- criterion 1: authorised access


@pytest.mark.parametrize("channel", CHANNELS)
@pytest.mark.parametrize("status", [AppointmentStatus.SCHEDULED, AppointmentStatus.COMPLETED])
def test_a_doctor_with_an_appointment_opens_the_patients_record(
    client, db_session, doctor, patient, channel, status
):
    book(db_session, doctor, patient, status)
    log_in(client, "synthetic.doctor")

    response = open_record(client, channel, patient.id)

    assert response.status_code == 200
    if channel == "api":
        assert response.json()["record_number"] == patient.record_number
        assert response.json()["full_name"] == "Ana Synthetic"
    else:
        assert "<h1>Ana Synthetic</h1>" in response.text
        assert patient.record_number in response.text


def test_the_record_is_opened_from_the_appointment_list(client, db_session, doctor, patient):
    book(db_session, doctor, patient)
    log_in(client, "synthetic.doctor")

    listing = client.get("/appointments", headers=HTML).text

    assert f'<a href="/records/patients/{patient.id}">Ana Synthetic</a>' in listing
    assert open_record(client, "page", patient.id).status_code == 200


# ---------------------------------------------------------------- criterion 2: refused access


@pytest.mark.parametrize("channel", CHANNELS)
def test_a_patient_of_another_doctor_is_refused(client, db_session, doctor, patient, channel):
    book(db_session, make_doctor(db_session, "synthetic.doctor.other"), patient)
    log_in(client, "synthetic.doctor")

    response = open_record(client, channel, patient.id)

    assert_refused(response, channel)
    assert "Ana Synthetic" not in response.text


@pytest.mark.parametrize("channel", CHANNELS)
def test_a_cancelled_appointment_gives_no_access(client, db_session, doctor, patient, channel):
    book(db_session, doctor, patient, AppointmentStatus.CANCELLED)
    log_in(client, "synthetic.doctor")

    assert_refused(open_record(client, channel, patient.id), channel)


@pytest.mark.parametrize("channel", CHANNELS)
def test_cancelling_the_last_appointment_ends_the_access(
    client, db_session, doctor, patient, channel
):
    appointment = book(db_session, doctor, patient)
    log_in(client, "synthetic.doctor")
    assert open_record(client, channel, patient.id).status_code == 200

    appointment.status = AppointmentStatus.CANCELLED
    db_session.commit()

    assert_refused(open_record(client, channel, patient.id), channel)


@pytest.mark.parametrize("channel", CHANNELS)
def test_altered_identifiers_are_refused_like_unrelated_patients(
    client, db_session, doctor, patient, channel
):
    # The doctor has an appointment with one patient and changes the id in the address.
    book(db_session, doctor, patient)
    others = [make_patient(db_session, f"Other Synthetic {n}") for n in range(3)]
    log_in(client, "synthetic.doctor")
    missing = max(p.id for p in [patient, *others]) + 1000

    unrelated = [open_record(client, channel, other.id) for other in others]
    unknown = open_record(client, channel, missing)

    for response in [*unrelated, unknown]:
        assert_refused(response, channel)
    # The same answer for an existing and a missing record: no way to learn which ids exist.
    assert unknown.status_code == unrelated[0].status_code
    if channel == "api":
        assert unknown.json() == unrelated[0].json()


@pytest.mark.parametrize("channel", CHANNELS)
def test_a_doctor_account_without_a_profile_opens_no_record(
    client, db_session, doctor, patient, channel
):
    book(db_session, doctor, patient)
    account(db_session, "synthetic.doctor.unlinked", Role.DOCTOR)
    log_in(client, "synthetic.doctor.unlinked")

    assert_refused(open_record(client, channel, patient.id), channel)


# ---------------------------------------------------------------- other roles and sessions


@pytest.mark.parametrize("role", [Role.RECEPTIONIST, Role.ADMINISTRATOR], ids=str)
def test_staff_open_records_through_the_api_but_not_the_doctors_view(
    client, db_session, patient, role
):
    account(db_session, f"synthetic.{role.value}", role)
    log_in(client, f"synthetic.{role.value}")

    assert open_record(client, "api", patient.id).status_code == 200
    page = open_record(client, "page", patient.id)
    assert page.status_code == 403
    assert "Your role does not have access to this page." in page.text


@pytest.mark.parametrize("channel", CHANNELS)
def test_records_need_a_session(client, db_session, doctor, patient, channel):
    book(db_session, doctor, patient)

    response = open_record(client, channel, patient.id)

    assert response.status_code == 401
    if channel == "api":
        assert response.json() == {"detail": NOT_AUTHENTICATED}
    else:
        assert "Please log in to continue." in response.text


def test_a_deactivated_doctor_can_no_longer_open_records(client, db_session, doctor, patient):
    book(db_session, doctor, patient)
    log_in(client, "synthetic.doctor")
    doctor.account.is_active = False
    db_session.commit()

    assert open_record(client, "api", patient.id).status_code == 401
    assert open_record(client, "page", patient.id).status_code == 401
