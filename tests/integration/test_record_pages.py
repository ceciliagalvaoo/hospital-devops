"""Integration tests for the doctor's view of a patient's record and the link from the
appointment list (T-06.2). Synthetic data only. The authorisation tests of US-06 are T-06.3.
"""

import re
from datetime import date, time
from html import unescape

import pytest
from fastapi.testclient import TestClient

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

PASSWORD = "synthetic-password"
HTML = {"Accept": "text/html"}


@pytest.fixture
def client(db_session):
    app.dependency_overrides[get_session] = lambda: db_session
    with TestClient(app, headers=HTML) as test_client:
        yield test_client
    app.dependency_overrides.pop(get_session, None)


def account(db_session, login: str, role: Role) -> StaffAccount:
    staff = StaffAccount(login=login, role=role)
    staff.set_password(PASSWORD)
    db_session.add(staff)
    db_session.commit()
    return staff


def log_in(client, login: str) -> None:
    token = re.search(r'name="csrf_token" value="([^"]+)"', client.get("/login").text).group(1)
    data = {"login": login, "password": PASSWORD, "csrf_token": token}
    assert client.post("/login", data=data, follow_redirects=False).status_code == 303


def make_doctor(db_session, login: str, name: str) -> Doctor:
    doctor = Doctor(
        account=account(db_session, login, Role.DOCTOR),
        full_name=name,
        specialisation=Specialisation.CARDIOLOGY,
    )
    db_session.add(doctor)
    db_session.commit()
    return doctor


def make_patient(db_session, name: str, phone=None) -> Patient:
    patient = Patient(full_name=name, date_of_birth=date(1990, 5, 17), phone=phone)
    db_session.add(patient)
    db_session.commit()
    return patient


def book(db_session, doctor, patient, day, start, status=AppointmentStatus.SCHEDULED):
    db_session.add(
        Appointment(
            doctor=doctor,
            patient=patient,
            appointment_date=day,
            start_time=start,
            reason=f"Reason {start:%H%M}",
            status=status,
        )
    )
    db_session.commit()


def text_of(html: str) -> str:
    return " ".join(unescape(re.sub(r"<[^>]+>", " ", html)).split())


@pytest.fixture
def doctor(db_session) -> Doctor:
    return make_doctor(db_session, "synthetic.doctor", "Dr Synthetic")


@pytest.fixture
def patient(db_session) -> Patient:
    return make_patient(db_session, "Ana Synthetic", phone="+351 910 000 000")


def test_the_appointment_list_links_to_the_records_of_related_patients(
    client, db_session, doctor, patient
):
    cancelled_only = make_patient(db_session, "Bruno Synthetic")
    book(db_session, doctor, patient, date(2027, 3, 1), time(9))
    book(db_session, doctor, patient, date(2027, 3, 2), time(9), AppointmentStatus.CANCELLED)
    book(
        db_session, doctor, cancelled_only, date(2027, 3, 1), time(10), AppointmentStatus.CANCELLED
    )
    log_in(client, "synthetic.doctor")

    html = client.get("/appointments").text

    link = f'<a href="/records/patients/{patient.id}">Ana Synthetic</a>'
    assert html.count(link) == 2  # also on the cancelled row: the patient is related
    assert f"/records/patients/{cancelled_only.id}" not in html  # only a cancelled appointment
    assert "Bruno Synthetic" in html


def test_staff_lists_have_no_record_links(client, db_session, doctor, patient):
    book(db_session, doctor, patient, date(2027, 3, 1), time(9))
    account(db_session, "synthetic.receptionist", Role.RECEPTIONIST)
    log_in(client, "synthetic.receptionist")

    assert "/records/patients/" not in client.get("/appointments").text


def test_a_doctor_opens_the_record_with_their_appointments_with_the_patient(
    client, db_session, doctor, patient
):
    other = make_doctor(db_session, "synthetic.doctor.other", "Dr Other")
    book(db_session, doctor, patient, date(2027, 3, 3), time(14), AppointmentStatus.COMPLETED)
    book(db_session, doctor, patient, date(2027, 3, 1), time(9))
    book(db_session, other, patient, date(2027, 3, 2), time(8))
    log_in(client, "synthetic.doctor")

    response = client.get(f"/records/patients/{patient.id}")

    page = text_of(response.text)
    assert response.status_code == 200
    assert "<h1>Ana Synthetic</h1>" in response.text
    assert (
        f"Record number {patient.record_number} Date of birth 1990-05-17 Phone +351 910 000 000 "
        "E-mail Not given Status Active" in page
    )
    rows = re.findall(r"<tr>\s*<td.*?</tr>", response.text, re.S)
    assert [text_of(row) for row in rows] == [
        "Mon 2027-03-01 09:00–09:30 Reason 0900 Scheduled",
        "Wed 2027-03-03 14:00–14:30 Reason 1400 Completed",
    ]  # the other doctor's appointment with the patient is not shown
    assert '<a href="/appointments">Back to your appointments</a>' in response.text
    assert "Edit contact details" not in page  # read-only for doctors


@pytest.mark.parametrize("case", ["unrelated", "cancelled-only", "unknown"])
def test_a_doctor_without_a_relationship_is_refused_with_an_explanation(
    client, db_session, doctor, patient, case
):
    if case == "cancelled-only":
        book(db_session, doctor, patient, date(2027, 3, 1), time(9), AppointmentStatus.CANCELLED)
    target = 999999 if case == "unknown" else patient.id
    log_in(client, "synthetic.doctor")

    response = client.get(f"/records/patients/{target}")

    assert response.status_code == 403
    assert "<h1>Access denied</h1>" in response.text
    assert "You can open only the records of patients who have an appointment with you." in (
        response.text
    )
    assert "Ana Synthetic" not in response.text


@pytest.mark.parametrize("role", [Role.RECEPTIONIST, Role.ADMINISTRATOR])
def test_the_doctors_record_view_is_for_doctors_only(client, db_session, patient, role):
    account(db_session, f"synthetic.{role.value}", role)
    log_in(client, f"synthetic.{role.value}")

    response = client.get(f"/records/patients/{patient.id}")

    assert response.status_code == 403
    assert "Your role does not have access to this page." in response.text


def test_the_record_needs_a_session(client, patient):
    response = client.get(f"/records/patients/{patient.id}")

    assert response.status_code == 401
    assert "Please log in to continue." in response.text
