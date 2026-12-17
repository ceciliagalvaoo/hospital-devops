"""Integration tests for the patient registration page and record page (T-03.3), and the
deactivation confirmation and inactive indicator (T-17.2).

Synthetic data only. The acceptance and access tests of US-03 over the API and the pages
are T-03.4 (#34), those of US-17 T-17.3 (#50) to T-17.5 (#52).
"""

import re
from datetime import date, time, timedelta
from html import unescape

import pytest
from fastapi.testclient import TestClient
from markupsafe import escape
from sqlalchemy import func, select

from app.appointments import hospital_now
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
from app.patients import MESSAGES

PASSWORD = "synthetic-password"
HTML = {"Accept": "text/html"}
PATIENT = {
    "full_name": "Synthetic Patient",
    "date_of_birth": "1990-05-17",
    "phone": "+55 11 90000-0000",
    "email": "patient@example.test",
}


@pytest.fixture
def client(db_session):
    app.dependency_overrides[get_session] = lambda: db_session
    with TestClient(app, headers=HTML) as test_client:
        yield test_client
    app.dependency_overrides.pop(get_session, None)


def form_token(html: str) -> str:
    return re.search(r'name="csrf_token" value="([^"]+)"', html).group(1)


def log_in(client, db_session, role: Role) -> None:
    account = StaffAccount(login=f"synthetic.{role.value}", role=role)
    account.set_password(PASSWORD)
    db_session.add(account)
    db_session.commit()
    token = form_token(client.get("/login").text)
    data = {"login": account.login, "password": PASSWORD, "csrf_token": token}
    assert client.post("/login", data=data, follow_redirects=False).status_code == 303


def submit(client, data):
    token = form_token(client.get("/patients/new").text)
    return client.post("/patients/new", data=data | {"csrf_token": token}, follow_redirects=False)


def input_tag(html: str, name: str) -> str:
    return re.search(rf'<input id="{name}"[^>]*>', html).group(0)


def text_of(html: str) -> str:
    return " ".join(unescape(re.sub(r"<[^>]+>", " ", html)).split())


@pytest.fixture
def receptionist(client, db_session):
    log_in(client, db_session, Role.RECEPTIONIST)


def test_patients_area_links_to_the_registration_form(client, receptionist):
    assert '<a href="/patients/new">Register a patient</a>' in client.get("/patients").text


def test_form_labels_every_field_and_marks_the_required_ones(client, receptionist):
    response = client.get("/patients/new")

    assert response.status_code == 200
    for name, label in [("full_name", "Full name"), ("date_of_birth", "Date of birth")]:
        assert (
            f'<label for="{name}">{label} <span class="required">(required)</span>' in response.text
        )
        assert 'aria-required="true"' in input_tag(response.text, name)
    for name, label in [("phone", "Phone"), ("email", "E-mail")]:
        assert f'<label for="{name}">{label}</label>' in response.text
    assert 'maxlength="120"' in input_tag(response.text, "full_name")
    assert 'min="1900-01-01"' in input_tag(response.text, "date_of_birth")
    assert "autofocus" in input_tag(response.text, "full_name")
    assert 'aria-current="true">Patients</a>' in response.text


def test_valid_registration_shows_the_record_with_a_confirmation(client, db_session, receptionist):
    response = submit(client, PATIENT)

    patient = db_session.scalars(select(Patient)).one()
    assert response.status_code == 303
    assert response.headers["location"] == f"/patients/{patient.id}?registered=1"
    page = text_of(client.get(response.headers["location"]).text)
    assert f"Patient registered with record number {patient.record_number}." in page
    assert (
        f"Record number {patient.record_number} Date of birth 1990-05-17 "
        "Phone +55 11 90000-0000 E-mail patient@example.test Status Active"
    ) in page


def test_record_without_contacts_and_without_the_confirmation(client, db_session, receptionist):
    submit(client, {"full_name": "Synthetic Patient", "date_of_birth": "1990-05-17"})
    patient = db_session.scalars(select(Patient)).one()

    page = text_of(client.get(f"/patients/{patient.id}").text)

    assert "Patient registered" not in page
    assert "Phone Not given E-mail Not given" in page


def test_invalid_registration_keeps_the_values_and_identifies_each_field(
    client, db_session, receptionist
):
    data = {"full_name": "", "date_of_birth": "", "phone": "12", "email": "patient@example.test"}

    response = submit(client, data)

    assert response.status_code == 422
    assert "<title>Error: Register a patient" in response.text
    summary = re.search(r'<div class="message error" role="alert".*?</div>', response.text, re.S)
    for name, key in [("full_name", "name_missing"), ("date_of_birth", "birth_missing")]:
        message = escape(MESSAGES[key])
        assert f'<a href="#{name}">{message}</a>' in summary.group(0)
        assert f'<p class="field-error" id="{name}-error">{message}</p>' in response.text
    phone = input_tag(response.text, "phone")
    assert 'aria-invalid="true"' in phone
    assert 'aria-describedby="phone-hint phone-error"' in phone
    assert 'value="12"' in phone
    assert 'value="patient@example.test"' in input_tag(response.text, "email")
    assert "aria-invalid" not in input_tag(response.text, "email")
    assert "autofocus" in input_tag(response.text, "full_name")
    assert db_session.scalar(select(func.count()).select_from(Patient)) == 0


def test_focus_moves_to_the_first_invalid_field(client, receptionist):
    response = submit(client, PATIENT | {"date_of_birth": "2999-01-01"})

    assert "autofocus" in input_tag(response.text, "date_of_birth")
    assert "autofocus" not in input_tag(response.text, "full_name")


@pytest.mark.parametrize("path", ["/patients/999999", "/patients/abc"])
def test_unknown_patient_records_are_not_found(client, receptionist, path):
    response = client.get(path)

    assert response.status_code == 404
    assert "Page not found" in response.text


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", "/patients/new"),
        ("GET", "/patients/1"),
        ("GET", "/patients/1/deactivate"),
        ("POST", "/patients/1/deactivate"),
    ],
)
def test_doctors_cannot_open_the_patient_pages(client, db_session, method, path):
    log_in(client, db_session, Role.DOCTOR)
    token = form_token(client.get("/login").text)

    response = client.request(method, path, data={"csrf_token": token}, follow_redirects=False)

    assert response.status_code == 403
    assert "Access denied" in response.text


# ---------------------------------------------------------------- deactivation (T-17.2)


@pytest.fixture
def patient(db_session) -> Patient:
    record = Patient(full_name="Synthetic Patient", date_of_birth=date(1990, 5, 17))
    db_session.add(record)
    db_session.commit()
    return record


@pytest.fixture
def doctor(db_session) -> Doctor:
    account = StaffAccount(login="synthetic.treating.doctor", role=Role.DOCTOR)
    account.set_password(PASSWORD)
    profile = Doctor(
        account=account, full_name="Dr Synthetic", specialisation=Specialisation.CARDIOLOGY
    )
    db_session.add(profile)
    db_session.commit()
    return profile


def book(db_session, patient, doctor, day: date, status=AppointmentStatus.SCHEDULED, hour=9):
    db_session.add(
        Appointment(
            patient=patient,
            doctor=doctor,
            appointment_date=day,
            start_time=time(hour),
            reason="Synthetic check-up",
            status=status,
        )
    )
    db_session.commit()


def deactivate_from_the_page(client, patient: Patient):
    token = form_token(client.get(f"/patients/{patient.id}/deactivate").text)
    return client.post(
        f"/patients/{patient.id}/deactivate", data={"csrf_token": token}, follow_redirects=False
    )


def test_the_record_links_to_the_confirmation(client, receptionist, patient):
    page = client.get(f"/patients/{patient.id}").text

    assert f'<a href="/patients/{patient.id}/deactivate">Deactivate patient</a>' in page


def test_the_confirmation_explains_and_counts_the_scheduled_appointments(
    client, db_session, receptionist, patient, doctor
):
    today = hospital_now().date()
    book(db_session, patient, doctor, today)  # today counts
    book(db_session, patient, doctor, today + timedelta(days=7))
    book(db_session, patient, doctor, today - timedelta(days=1))  # past: not counted
    book(db_session, patient, doctor, today + timedelta(days=8), AppointmentStatus.CANCELLED)

    response = client.get(f"/patients/{patient.id}/deactivate")

    assert response.status_code == 200
    page = text_of(response.text)
    assert f"Deactivate the record of Synthetic Patient ({patient.record_number})" in page
    assert "New appointments for them are refused" in page
    assert "every appointment and the medical records are kept" in page
    assert "Synthetic Patient has 2 scheduled appointments from today. They stay booked" in page
    assert '<a href="/appointments">Appointments</a>' in response.text
    assert ">Deactivate patient</button>" in response.text
    assert f'<a href="/patients/{patient.id}">Cancel</a>' in response.text
    db_session.expire_all()
    assert patient.is_active  # opening the confirmation changes nothing


def test_the_confirmation_of_a_patient_with_one_or_no_scheduled_appointment(
    client, db_session, receptionist, patient, doctor
):
    page = text_of(client.get(f"/patients/{patient.id}/deactivate").text)
    assert "Synthetic Patient has no scheduled appointments from today." in page

    book(db_session, patient, doctor, hospital_now().date())
    page = text_of(client.get(f"/patients/{patient.id}/deactivate").text)
    assert "Synthetic Patient has 1 scheduled appointment from today. It stays booked" in page


@pytest.mark.parametrize("role", [Role.RECEPTIONIST, Role.ADMINISTRATOR], ids=str)
def test_confirming_deactivates_and_shows_the_record_as_inactive(client, db_session, patient, role):
    log_in(client, db_session, role)

    response = deactivate_from_the_page(client, patient)

    assert response.status_code == 303
    assert response.headers["location"] == f"/patients/{patient.id}?deactivated=1"
    db_session.expire_all()
    assert not patient.is_active
    record = client.get(response.headers["location"]).text
    assert "The record of Synthetic Patient was deactivated." in record
    assert '<h1>Synthetic Patient <span class="status-inactive">Inactive</span></h1>' in record
    assert "Deactivate patient" not in record


def test_an_inactive_patient_is_marked_in_the_record_the_search_and_the_confirmation(
    client, db_session, receptionist, patient
):
    deactivate_from_the_page(client, patient)

    record = text_of(client.get(f"/patients/{patient.id}").text)
    assert "This patient is inactive: new appointments for them are refused." in record
    found = client.get("/patients?q=synthetic").text
    row = re.search(r'<tr class="inactive">.*?</tr>', found, re.S).group(0)
    assert '<span class="status-inactive">Inactive</span>' in row
    again = client.get(f"/patients/{patient.id}/deactivate")
    assert "The record of Synthetic Patient is already inactive." in text_of(again.text)
    assert "<form" not in again.text.split("<main", 1)[-1].split("</main>")[0]


def test_the_appointment_lists_and_the_doctors_record_mark_the_inactive_patient(
    client, db_session, receptionist, patient, doctor
):
    book(db_session, patient, doctor, hospital_now().date() + timedelta(days=7))
    assert "status-inactive" not in client.get("/appointments").text

    deactivate_from_the_page(client, patient)

    rows = re.findall(r"<tr[^>]*>\s*<td.*?</tr>", client.get("/appointments").text, re.S)
    assert len(rows) == 1
    assert '<span class="status-inactive">Inactive</span>' in rows[0]
    # The treating doctor sees it too, in their list and the patient's record.
    with TestClient(app, headers=HTML) as doctor_browser:
        token = form_token(doctor_browser.get("/login").text)
        data = {"login": "synthetic.treating.doctor", "password": PASSWORD, "csrf_token": token}
        doctor_browser.post("/login", data=data, follow_redirects=False)
        listed = doctor_browser.get("/appointments").text
        assert '<span class="status-inactive">Inactive</span>' in listed
        record = doctor_browser.get(f"/records/patients/{patient.id}").text
        assert '<h1>Synthetic Patient <span class="status-inactive">Inactive</span></h1>' in record


@pytest.mark.parametrize("path", ["/patients/999999/deactivate", "/patients/abc/deactivate"])
def test_unknown_patients_have_no_deactivation(client, receptionist, path):
    assert client.get(path).status_code == 404
