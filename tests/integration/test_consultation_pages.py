"""Integration tests for the consultation form, its link from the appointment list and the
completion confirmation (T-07.3). Synthetic data only. The tests of US-07 are T-07.4 (#112).
"""

import re
from datetime import date, time, timedelta
from html import unescape

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text

from app.appointments import hospital_now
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


def token(html: str) -> str:
    return re.search(r'name="csrf_token" value="([^"]+)"', html).group(1)


def log_in(client, login: str) -> None:
    data = {"login": login, "password": PASSWORD, "csrf_token": token(client.get("/login").text)}
    assert client.post("/login", data=data, follow_redirects=False).status_code == 303


def make_doctor(db_session, login: str) -> Doctor:
    doctor = Doctor(
        account=account(db_session, login, Role.DOCTOR),
        full_name=f"Dr {login}",
        specialisation=Specialisation.CARDIOLOGY,
    )
    db_session.add(doctor)
    db_session.commit()
    return doctor


def text_of(html: str) -> str:
    return " ".join(unescape(re.sub(r"<[^>]+>", " ", html)).split())


@pytest.fixture
def today() -> date:
    return hospital_now().date()


@pytest.fixture
def doctor(db_session) -> Doctor:
    return make_doctor(db_session, "synthetic.doctor")


@pytest.fixture
def patient(db_session) -> Patient:
    patient = Patient(full_name="Ana Synthetic", date_of_birth=date(1990, 5, 17))
    db_session.add(patient)
    db_session.commit()
    return patient


def book(db_session, doctor, patient, day, start=time(9), status=AppointmentStatus.SCHEDULED):
    appointment = Appointment(
        doctor=doctor,
        patient=patient,
        appointment_date=day,
        start_time=start,
        reason="Follow-up visit",
        status=status,
    )
    db_session.add(appointment)
    db_session.commit()
    return appointment


def link(appointment) -> str:
    return f'href="/appointments/{appointment.id}/consultation"'


def submit(client, appointment, **fields):
    form = client.get(f"/appointments/{appointment.id}/consultation")
    data = {
        "csrf_token": token(form.text),
        "visit_date": appointment.appointment_date.isoformat(),
        "diagnosis": "Synthetic diagnosis",
        "notes": "Synthetic notes.",
    } | fields
    return client.post(
        f"/appointments/{appointment.id}/consultation", data=data, follow_redirects=False
    )


def status_of(db_session, appointment) -> str:
    return db_session.scalar(
        text("SELECT status FROM appointments WHERE id = :id"), {"id": appointment.id}
    )


def test_the_list_links_scheduled_appointments_from_their_date_on(
    client, db_session, doctor, patient, today
):
    past = book(db_session, doctor, patient, today - timedelta(days=1))
    current = book(db_session, doctor, patient, today, time(10))
    upcoming = book(db_session, doctor, patient, today + timedelta(days=1))
    done = book(
        db_session, doctor, patient, today - timedelta(days=2), status=AppointmentStatus.COMPLETED
    )
    cancelled = book(
        db_session, doctor, patient, today - timedelta(days=3), status=AppointmentStatus.CANCELLED
    )
    log_in(client, "synthetic.doctor")

    html = client.get("/appointments").text

    assert link(past) in html and link(current) in html
    for absent in (upcoming, done, cancelled):
        assert link(absent) not in html
    hidden = f"for Ana Synthetic, {past.appointment_date.isoformat()} 09:00"
    assert f'Record consultation<span class="visually-hidden"> {hidden}</span>' in html


def test_staff_lists_have_no_consultation_links(client, db_session, doctor, patient, today):
    book(db_session, doctor, patient, today)
    account(db_session, "synthetic.receptionist", Role.RECEPTIONIST)
    log_in(client, "synthetic.receptionist")

    assert "/consultation" not in client.get("/appointments").text


def test_the_form_shows_the_appointment_and_the_clinical_fields(
    client, db_session, doctor, patient, today
):
    appointment = book(db_session, doctor, patient, today - timedelta(days=1))
    log_in(client, "synthetic.doctor")

    response = client.get(f"/appointments/{appointment.id}/consultation")

    page = text_of(response.text)
    assert response.status_code == 200
    assert "<h1>Record the consultation</h1>" in response.text
    assert f"Patient Ana Synthetic ({patient.record_number})" in page
    assert f"{appointment.appointment_date.isoformat()}, 09:00–09:30 Reason Follow-up visit" in page
    assert f'name="visit_date" type="date" value="{appointment.appointment_date.isoformat()}"' in (
        response.text
    )
    assert "Visit date (required)" in page and "Diagnosis (required)" in page
    assert "Notes (required)" in page and '<textarea id="notes"' in response.text
    assert 'maxlength="200"' in response.text and 'maxlength="4000"' in response.text
    assert "The record cannot be changed afterwards." in page
    assert '<button type="submit">Complete consultation</button>' in response.text


def test_completing_the_form_confirms_the_completed_appointment(
    client, db_session, doctor, patient, today
):
    appointment = book(db_session, doctor, patient, today - timedelta(days=1))
    log_in(client, "synthetic.doctor")

    response = submit(client, appointment, visit_date=today.isoformat())

    assert response.status_code == 303
    assert response.headers["location"] == f"/appointments?completed={appointment.id}"
    confirmation = client.get(response.headers["location"])
    page = text_of(confirmation.text)
    assert (
        f"Consultation recorded: Ana Synthetic ({patient.record_number}) on "
        f"{appointment.appointment_date:%A}, {appointment.appointment_date.isoformat()}. "
        "The appointment is completed." in page
    )
    assert '<tr class="highlight">' in confirmation.text
    assert link(appointment) not in confirmation.text  # completed: no longer recordable
    assert status_of(db_session, appointment) == "completed"
    saved = db_session.scalars(select(MedicalRecord)).one()
    assert (saved.visit_date, saved.diagnosis, saved.notes) == (
        today,
        "Synthetic diagnosis",
        "Synthetic notes.",
    )


def test_invalid_fields_are_shown_and_kept_and_nothing_is_saved(
    client, db_session, doctor, patient, today
):
    appointment = book(db_session, doctor, patient, today - timedelta(days=1))
    log_in(client, "synthetic.doctor")

    response = submit(client, appointment, diagnosis="  ", notes="Kept <notes>")

    page = text_of(response.text)
    assert response.status_code == 422
    assert "<title>Error: Record the consultation" in response.text
    assert "The consultation was not recorded. Check these fields:" in page
    assert "Enter the diagnosis." in page
    assert ">Kept &lt;notes&gt;</textarea>" in response.text
    assert 'id="diagnosis" name="diagnosis" type="text" value="  "' in response.text
    assert db_session.scalar(select(func.count()).select_from(MedicalRecord)) == 0
    assert status_of(db_session, appointment) == "scheduled"


def test_the_confirmation_is_only_for_the_doctors_own_appointment(
    client, db_session, doctor, patient, today
):
    other = book(db_session, make_doctor(db_session, "synthetic.doctor.other"), patient, today)
    log_in(client, "synthetic.doctor")

    assert "Consultation recorded" not in client.get(f"/appointments?completed={other.id}").text


@pytest.mark.parametrize(
    ("state", "title"),
    [
        (AppointmentStatus.COMPLETED, "Consultation already recorded"),
        (AppointmentStatus.CANCELLED, "Appointment cancelled"),
    ],
)
def test_a_closed_appointment_explains_why_it_cannot_be_recorded(
    client, db_session, doctor, patient, today, state, title
):
    appointment = book(db_session, doctor, patient, today, status=state)
    log_in(client, "synthetic.doctor")

    response = client.get(f"/appointments/{appointment.id}/consultation")

    assert response.status_code == 409
    assert f"<h1>{title}</h1>" in response.text


def test_another_doctors_appointment_is_refused_with_an_explanation(
    client, db_session, doctor, patient, today
):
    other = book(db_session, make_doctor(db_session, "synthetic.doctor.other"), patient, today)
    log_in(client, "synthetic.doctor")
    data = {
        "csrf_token": token(client.get("/appointments").text),  # the page's logout form
        "visit_date": today.isoformat(),
        "diagnosis": "Synthetic diagnosis",
        "notes": "Synthetic notes.",
    }

    shown = client.get(f"/appointments/{other.id}/consultation")
    posted = client.post(f"/appointments/{other.id}/consultation", data=data)

    for response in (shown, posted):
        assert response.status_code == 403
        assert "<h1>Access denied</h1>" in response.text
        assert "You can record consultations only for your own appointments." in response.text
    assert status_of(db_session, other) == "scheduled"


@pytest.mark.parametrize("role", [Role.RECEPTIONIST, Role.ADMINISTRATOR], ids=str)
def test_the_form_is_for_doctors_only(client, db_session, doctor, patient, today, role):
    appointment = book(db_session, doctor, patient, today)
    account(db_session, f"synthetic.{role.value}", role)
    log_in(client, f"synthetic.{role.value}")

    response = client.get(f"/appointments/{appointment.id}/consultation")

    assert response.status_code == 403
    assert "Your role does not have access to this page." in response.text


def test_an_unknown_appointment_is_not_found(client, db_session, doctor):
    log_in(client, "synthetic.doctor")

    assert client.get("/appointments/999999/consultation").status_code == 404


def test_the_form_needs_a_session(client, db_session, doctor, patient, today):
    appointment = book(db_session, doctor, patient, today)

    response = client.get(f"/appointments/{appointment.id}/consultation")

    assert response.status_code == 401
    assert "Please log in to continue." in response.text


def test_a_record_saved_in_the_meantime_is_reported_and_nothing_changes(
    client, db_session, doctor, patient, today
):
    appointment = book(db_session, doctor, patient, today)
    log_in(client, "synthetic.doctor")
    form = client.get(f"/appointments/{appointment.id}/consultation")
    db_session.execute(
        text(
            "INSERT INTO medical_records (appointment_id, patient_id, doctor_id, visit_date, "
            "diagnosis, notes) VALUES (:a, :p, :d, :v, 'Earlier', 'Earlier notes')"
        ),
        {"a": appointment.id, "p": patient.id, "d": doctor.id, "v": today},
    )
    db_session.commit()
    data = {
        "csrf_token": token(form.text),
        "visit_date": today.isoformat(),
        "diagnosis": "Synthetic diagnosis",
        "notes": "Synthetic notes.",
    }

    response = client.post(f"/appointments/{appointment.id}/consultation", data=data)

    assert response.status_code == 409
    assert "<h1>Consultation already recorded</h1>" in response.text
    assert status_of(db_session, appointment) == "scheduled"
