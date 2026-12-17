"""Acceptance and access tests of US-17, deactivate a patient: deactivation, retention of the
patient's data and denied doctor access (T-17.3, #50).

Every case runs through both ways of deactivating a patient: the JSON API
(`POST /api/patients/<id>/deactivate`) and the confirmation page
(`POST /patients/<id>/deactivate`), by a receptionist and an administrator. The retention of
appointments and medical records and the refusal of new bookings are T-17.4 (#51). Synthetic
data only.
"""

import re
from datetime import date, time

import pytest
from fastapi.testclient import TestClient

from app.access import NOT_AUTHENTICATED, NOT_PERMITTED
from app.db import get_session
from app.main import app
from app.models import Appointment, Doctor, Patient, Role, Specialisation, StaffAccount
from tests.csrf import csrf_headers

PASSWORD = "synthetic-password"
HTML = {"Accept": "text/html"}
JSON = {"Accept": "application/json"}
CHANNELS = ["api", "page"]
ALLOWED_ROLES = [Role.RECEPTIONIST, Role.ADMINISTRATOR]


@pytest.fixture
def client(db_session):
    app.dependency_overrides[get_session] = lambda: db_session
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.pop(get_session, None)


def browser() -> TestClient:
    """Another browser, with its own cookies, sharing the overridden database session."""
    return TestClient(app)


def account(db_session, login: str, role: Role) -> StaffAccount:
    staff = StaffAccount(login=login, role=role)
    staff.set_password(PASSWORD)
    db_session.add(staff)
    db_session.commit()
    return staff


def log_in(client, login: str) -> None:
    data = {"login": login, "password": PASSWORD}
    assert client.post("/auth/login", data=data, headers=csrf_headers(client)).status_code == 200


def registered_patient(db_session, name: str) -> Patient:
    record = Patient(
        full_name=name,
        date_of_birth=date(1990, 5, 17),
        phone="+385 1 555 0101",
        email="synthetic.patient@example.org",
    )
    db_session.add(record)
    db_session.commit()
    return record


@pytest.fixture
def patient(db_session) -> Patient:
    return registered_patient(db_session, "Synthetic Target Patient")


@pytest.fixture
def staff(client, db_session, request) -> StaffAccount:
    """A receptionist or an administrator, logged in: ``request.param`` is the role."""
    member = account(db_session, f"synthetic.{request.param.value}", request.param)
    log_in(client, member.login)
    return member


def deactivate(client, channel: str, patient_id: int):
    headers = csrf_headers(client)
    if channel == "api":
        return client.post(f"/api/patients/{patient_id}/deactivate", headers=headers | JSON)
    return client.post(
        f"/patients/{patient_id}/deactivate", headers=headers | HTML, follow_redirects=False
    )


def succeeded(response, channel: str) -> bool:
    if channel == "api":
        return response.status_code == 200
    return response.status_code == 303 and response.headers["location"].endswith("deactivated=1")


def snapshot(db_session, patient: Patient) -> tuple:
    """Everything of the record except its status, as the database holds it."""
    db_session.expire_all()
    return (
        patient.record_number,
        patient.full_name,
        patient.date_of_birth,
        patient.phone,
        patient.email,
    )


def is_active(db_session, patient: Patient) -> bool:
    db_session.expire_all()
    return patient.is_active


def text_of(html: str) -> str:
    return " ".join(re.sub(r"<[^>]+>", " ", html).split())


# ---------------------------------------------------------------- deactivation and retention


@pytest.mark.parametrize("channel", CHANNELS)
@pytest.mark.parametrize("staff", ALLOWED_ROLES, ids=str, indirect=True)
def test_receptionists_and_administrators_deactivate_and_the_record_is_retained(
    client, db_session, staff, patient, channel
):
    before = snapshot(db_session, patient)

    response = deactivate(client, channel, patient.id)

    assert succeeded(response, channel)
    assert not is_active(db_session, patient)
    # Only the status changed: the record number, name, date of birth and contacts are kept.
    assert snapshot(db_session, patient) == before


@pytest.mark.parametrize("channel", CHANNELS)
@pytest.mark.parametrize("staff", ALLOWED_ROLES, ids=str, indirect=True)
def test_the_retained_record_is_still_found_and_opened(client, db_session, staff, patient, channel):
    deactivate(client, channel, patient.id)

    opened = client.get(f"/api/patients/{patient.id}", headers=JSON).json()
    assert (opened["record_number"], opened["is_active"]) == (patient.record_number, False)
    found = client.get("/api/patients?q=target", headers=JSON).json()["patients"]
    assert [p["record_number"] for p in found] == [patient.record_number]
    page = text_of(client.get(f"/patients/{patient.id}", headers=HTML).text)
    for kept in [patient.record_number, "1990-05-17", "+385 1 555 0101", "example.org"]:
        assert kept in page
    assert "Inactive" in page


@pytest.mark.parametrize("channel", CHANNELS)
@pytest.mark.parametrize("staff", [Role.RECEPTIONIST], ids=str, indirect=True)
def test_other_patients_stay_active(client, db_session, staff, patient, channel):
    other = registered_patient(db_session, "Synthetic Other Patient")

    deactivate(client, channel, patient.id)

    assert not is_active(db_session, patient)
    assert is_active(db_session, other)


@pytest.mark.parametrize("channel", CHANNELS)
@pytest.mark.parametrize("staff", [Role.RECEPTIONIST], ids=str, indirect=True)
def test_deactivating_an_inactive_patient_changes_nothing(
    client, db_session, staff, patient, channel
):
    deactivate(client, channel, patient.id)
    before = snapshot(db_session, patient)

    response = deactivate(client, channel, patient.id)

    assert succeeded(response, channel)
    assert not is_active(db_session, patient)
    assert snapshot(db_session, patient) == before


@pytest.mark.parametrize("staff", [Role.RECEPTIONIST], ids=str, indirect=True)
def test_editing_the_contacts_of_an_inactive_patient_keeps_it_inactive(
    client, db_session, staff, patient
):
    deactivate(client, "api", patient.id)

    response = client.post(
        f"/api/patients/{patient.id}/contacts",
        data={"phone": "+385 1 555 0102", "email": ""},
        headers=csrf_headers(client) | JSON,
    )

    assert (response.status_code, response.json()["is_active"]) == (200, False)
    assert not is_active(db_session, patient)


@pytest.mark.parametrize("channel", CHANNELS)
@pytest.mark.parametrize("staff", [Role.RECEPTIONIST], ids=str, indirect=True)
def test_an_unknown_patient_is_not_found(client, db_session, staff, patient, channel):
    assert deactivate(client, channel, patient.id + 1000).status_code == 404
    assert is_active(db_session, patient)


# ---------------------------------------------------------------- denied access


@pytest.fixture
def treating_doctor(db_session, patient) -> StaffAccount:
    """A doctor with a scheduled appointment with the patient, so allowed to open the record."""
    doctor = account(db_session, "synthetic.doctor", Role.DOCTOR)
    profile = Doctor(
        account=doctor, full_name="Dr Synthetic", specialisation=Specialisation.CARDIOLOGY
    )
    db_session.add(
        Appointment(
            patient=patient,
            doctor=profile,
            appointment_date=date(2030, 1, 7),
            start_time=time(9),
            reason="Synthetic check-up",
        )
    )
    db_session.commit()
    return doctor


@pytest.mark.parametrize("channel", CHANNELS)
@pytest.mark.parametrize("treats", [False, True], ids=["other doctor", "treating doctor"])
def test_doctors_are_refused(client, db_session, patient, channel, treats, request):
    if treats:
        login = request.getfixturevalue("treating_doctor").login
        log_in(client, login)
        assert client.get(f"/api/patients/{patient.id}", headers=JSON).status_code == 200
    else:
        log_in(client, account(db_session, "synthetic.doctor.other", Role.DOCTOR).login)

    response = deactivate(client, channel, patient.id)

    assert response.status_code == 403
    if channel == "api":
        assert response.json() == {"detail": NOT_PERMITTED}
    else:
        assert "Access denied" in response.text
    assert is_active(db_session, patient)


def test_doctors_cannot_open_the_confirmation(client, db_session, patient, treating_doctor):
    log_in(client, treating_doctor.login)

    response = client.get(f"/patients/{patient.id}/deactivate", headers=HTML)

    assert response.status_code == 403
    assert "Deactivate patient</button>" not in response.text
    assert "Synthetic Target Patient" not in response.text


@pytest.mark.parametrize("channel", CHANNELS)
def test_deactivation_without_a_session_is_refused(client, db_session, patient, channel):
    response = deactivate(client, channel, patient.id)

    assert response.status_code == 401
    if channel == "api":
        assert response.json() == {"detail": NOT_AUTHENTICATED}
    else:
        assert "Please log in to continue." in response.text
    assert is_active(db_session, patient)


def test_the_confirmation_without_a_session_shows_the_login_page(client, patient):
    response = client.get(f"/patients/{patient.id}/deactivate", headers=HTML)

    assert response.status_code == 401
    assert "Please log in to continue." in response.text
    assert "Synthetic Target Patient" not in response.text


@pytest.mark.parametrize("channel", CHANNELS)
def test_a_deactivated_receptionist_can_no_longer_deactivate(client, db_session, patient, channel):
    receptionist = account(db_session, "synthetic.receptionist", Role.RECEPTIONIST)
    administrator = account(db_session, "synthetic.administrator", Role.ADMINISTRATOR)
    log_in(client, receptionist.login)
    with browser() as admin:
        log_in(admin, administrator.login)
        url = f"/api/staff/{receptionist.id}/deactivate"
        assert admin.post(url, headers=csrf_headers(admin)).status_code == 200

    assert deactivate(client, channel, patient.id).status_code == 401
    assert is_active(db_session, patient)
