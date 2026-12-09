"""Integration tests for the doctor's medical history page of a patient and its empty state
(T-08.2, #117). Synthetic data only. The ordering and access tests of US-08 are T-08.3."""

import re
from datetime import UTC, date, datetime, time
from html import unescape

import pytest
from fastapi.testclient import TestClient

from app.db import get_session
from app.main import app
from app.models import (
    Appointment,
    AppointmentStatus,
    Doctor,
    MedicalRecord,
    Patient,
    Role,
    Specialisation,
    StaffAccount,
)

PASSWORD = "synthetic-password"
HTML = {"Accept": "text/html"}
EMPTY = (
    "No medical records yet. A record is added here when a doctor completes a consultation "
    "with this patient."
)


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


def make_doctor(db_session, login: str, name: str, specialisation) -> Doctor:
    doctor = Doctor(
        account=account(db_session, login, Role.DOCTOR),
        full_name=name,
        specialisation=specialisation,
    )
    db_session.add(doctor)
    db_session.commit()
    return doctor


def book(db_session, doctor, patient, day, start, status) -> Appointment:
    appointment = Appointment(
        doctor=doctor,
        patient=patient,
        appointment_date=day,
        start_time=start,
        reason="Synthetic reason",
        status=status,
    )
    db_session.add(appointment)
    db_session.commit()
    return appointment


def consultation(db_session, doctor, patient, day, diagnosis, notes, saved_at) -> MedicalRecord:
    done = book(db_session, doctor, patient, day, time(9), AppointmentStatus.COMPLETED)
    record = MedicalRecord(
        appointment_id=done.id,
        patient_id=patient.id,
        doctor_id=doctor.id,
        visit_date=day,
        diagnosis=diagnosis,
        notes=notes,
        created_at=saved_at,
    )
    db_session.add(record)
    db_session.commit()
    return record


def text_of(html: str) -> str:
    return " ".join(unescape(re.sub(r"<[^>]+>", " ", html)).split())


def cards(html: str) -> list[str]:
    return [text_of(card) for card in re.findall(r'<li class="card">(.*?)</li>', html, re.S)]


@pytest.fixture
def doctor(db_session) -> Doctor:
    return make_doctor(db_session, "synthetic.doctor", "Dr Synthetic", Specialisation.CARDIOLOGY)


@pytest.fixture
def patient(db_session) -> Patient:
    patient = Patient(full_name="Ana Synthetic", date_of_birth=date(1990, 5, 17))
    db_session.add(patient)
    db_session.commit()
    return patient


@pytest.fixture
def authorised(db_session, doctor, patient) -> Appointment:
    return book(db_session, doctor, patient, date(2027, 3, 1), time(9), AppointmentStatus.SCHEDULED)


def test_the_patients_record_links_to_the_history(client, patient, authorised):
    log_in(client, "synthetic.doctor")

    response = client.get(f"/records/patients/{patient.id}")

    assert f'<a href="/records/patients/{patient.id}/history">Read the medical history</a>' in (
        response.text
    )


def test_the_history_shows_every_consultation_oldest_first_with_its_author(
    client, db_session, doctor, patient, authorised
):
    colleague = make_doctor(
        db_session, "synthetic.colleague", "Dr Colleague", Specialisation.GENERAL_PRACTICE
    )
    consultation(
        db_session,
        doctor,
        patient,
        date(2026, 11, 18),
        "Hypertension",
        "Blood pressure 150/95.\nReview in four weeks.",
        datetime(2026, 11, 18, 10, 5, tzinfo=UTC),
    )
    consultation(
        db_session,
        colleague,
        patient,
        date(2026, 6, 30),
        "Seasonal allergy",
        "Antihistamine for two weeks.",
        datetime(2026, 6, 30, 7, 40, tzinfo=UTC),
    )
    log_in(client, "synthetic.doctor")

    response = client.get(f"/records/patients/{patient.id}/history")

    assert response.status_code == 200
    assert "<title>Medical history of Ana Synthetic" in response.text
    assert "<h1>Medical history of Ana Synthetic</h1>" in response.text
    page = text_of(response.text)
    assert (
        re.sub(r"<[^>]+>", "", response.text).count(
            f"Record number {patient.record_number}, born 1990-05-17."
        )
        == 1
    )
    assert "2 consultations, from the oldest to the most recent, by every doctor" in page
    assert cards(response.text) == [
        # Saved times are shown in the hospital's time zone (Europe/Zagreb: UTC+2 in summer).
        "Tuesday, 2026-06-30 Diagnosis Seasonal allergy Notes Antihistamine for two weeks. "
        "Doctor Dr Colleague, General practice Recorded 2026-06-30 09:40",
        "Wednesday, 2026-11-18 Diagnosis Hypertension Notes Blood pressure 150/95. Review in "
        "four weeks. Doctor Dr Synthetic, Cardiology Recorded 2026-11-18 11:05",
    ]
    assert '<dd class="notes">Blood pressure 150/95.\nReview in four weeks.</dd>' in response.text
    assert EMPTY not in page
    assert f'<a href="/records/patients/{patient.id}">Back to the patient\'s record</a>' in (
        response.text
    )


def test_one_consultation_is_counted_in_the_singular(
    client, db_session, doctor, patient, authorised
):
    consultation(db_session, doctor, patient, date(2026, 11, 18), "Hypertension", "Notes.", None)
    log_in(client, "synthetic.doctor")

    page = text_of(client.get(f"/records/patients/{patient.id}/history").text)

    assert "1 consultation, from the oldest" in page


def test_a_patient_without_records_shows_the_empty_state(client, patient, authorised):
    log_in(client, "synthetic.doctor")

    response = client.get(f"/records/patients/{patient.id}/history")

    assert response.status_code == 200
    assert f'<p class="message notice" role="status">{EMPTY}</p>' in response.text
    assert '<ol class="history">' not in response.text


def test_clinical_text_is_escaped(client, db_session, doctor, patient, authorised):
    consultation(
        db_session, doctor, patient, date(2026, 11, 18), "<b>Bold</b>", "<script>x</script>", None
    )
    log_in(client, "synthetic.doctor")

    response = client.get(f"/records/patients/{patient.id}/history")

    assert "<script>x</script>" not in response.text
    assert "&lt;script&gt;x&lt;/script&gt;" in response.text
    assert "&lt;b&gt;Bold&lt;/b&gt;" in response.text


@pytest.mark.parametrize("case", ["unrelated", "cancelled-only", "unknown"])
def test_a_doctor_without_a_relationship_is_refused_with_an_explanation(
    client, db_session, doctor, patient, case
):
    if case == "cancelled-only":
        book(db_session, doctor, patient, date(2027, 3, 1), time(9), AppointmentStatus.CANCELLED)
    target = 999999 if case == "unknown" else patient.id
    log_in(client, "synthetic.doctor")

    response = client.get(f"/records/patients/{target}/history")

    assert response.status_code == 403
    assert "<h1>Access denied</h1>" in response.text
    assert "You can open only the records of patients who have an appointment with you." in (
        response.text
    )
    assert "Ana Synthetic" not in response.text


@pytest.mark.parametrize("role", [Role.RECEPTIONIST, Role.ADMINISTRATOR], ids=str)
def test_the_history_page_is_for_doctors_only(client, db_session, patient, authorised, role):
    account(db_session, f"synthetic.{role.value}", role)
    log_in(client, f"synthetic.{role.value}")

    response = client.get(f"/records/patients/{patient.id}/history")

    assert response.status_code == 403
    assert "Your role does not have access to this page." in response.text
    assert "Medical history of" not in response.text


def test_the_history_page_needs_a_session(client, patient):
    response = client.get(f"/records/patients/{patient.id}/history")

    assert response.status_code == 401
    assert "Please log in to continue." in response.text
