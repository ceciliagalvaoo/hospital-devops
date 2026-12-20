"""Integration tests for the appointment-edit form and the "Change" action of the appointment
list (T-11.2, #89). Synthetic data only; the hospital clock is fixed. The acceptance and access
tests of US-11 are T-11.3 (#90)."""

import re
from datetime import date, datetime, time
from html import unescape

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

import app.routes.appointment_pages as pages
from app.appointments import MESSAGES, NOT_UPDATABLE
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

PASSWORD = "synthetic-password"
HTML = {"Accept": "text/html"}
NOW = datetime(2027, 2, 26, 10, 0)  # a Friday, before the booked Monday
MONDAY = date(2027, 3, 1)


@pytest.fixture
def client(db_session, monkeypatch):
    monkeypatch.setattr(pages, "hospital_now", lambda: NOW)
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


def token(client, path: str = "/login") -> str:
    return re.search(r'name="csrf_token" value="([^"]+)"', client.get(path).text).group(1)


def log_in(client, login: str) -> None:
    data = {"login": login, "password": PASSWORD, "csrf_token": token(client)}
    assert client.post("/login", data=data, follow_redirects=False).status_code == 303


def text_of(html: str) -> str:
    return " ".join(unescape(re.sub(r"<[^>]+>", " ", html)).split())


def main_of(html: str) -> str:
    return html.split("<main", 1)[1]


def registered_doctor(db_session, login: str, name: str) -> Doctor:
    profile = Doctor(
        account=account(db_session, login, Role.DOCTOR),
        full_name=name,
        specialisation=Specialisation.NEUROLOGY,
    )
    profile.availability = [
        AvailabilityRange(weekday=Weekday.MONDAY, start_time=time(8), end_time=time(12))
    ]
    db_session.add(profile)
    db_session.commit()
    return profile


@pytest.fixture
def doctor(db_session) -> Doctor:
    return registered_doctor(db_session, "synthetic.doctor", "Dr Synthetic")


@pytest.fixture
def patient(db_session) -> Patient:
    record = Patient(full_name="Ana Synthetic", date_of_birth=date(1990, 5, 17))
    db_session.add(record)
    db_session.commit()
    return record


def book(db_session, doctor, patient, start=time(9), status=AppointmentStatus.SCHEDULED):
    appointment = Appointment(
        doctor_id=doctor.id,
        patient=patient,
        appointment_date=MONDAY,
        start_time=start,
        reason="Synthetic follow-up",
        status=status,
    )
    db_session.add(appointment)
    db_session.commit()
    return appointment


@pytest.fixture
def appointment(db_session, doctor, patient) -> Appointment:
    return book(db_session, doctor, patient)


@pytest.fixture
def receptionist(db_session, client) -> StaffAccount:
    staff = account(db_session, "synthetic.receptionist", Role.RECEPTIONIST)
    log_in(client, "synthetic.receptionist")
    return staff


def form(appointment, **fields) -> dict[str, str]:
    return {
        "doctor_id": str(appointment.doctor_id),
        "appointment_date": "2027-03-01",
        "start_time": "09:00",
        "reason": "Synthetic follow-up",
    } | fields


def submit(client, appointment_id: int, data: dict):
    path = f"/appointments/{appointment_id}/edit"
    data = data | {"csrf_token": token(client, "/appointments")}
    return client.post(path, data=data, follow_redirects=False)


def row(db_session, appointment_id: int) -> tuple:
    return db_session.execute(
        text(
            "SELECT doctor_id, appointment_date, start_time, reason, status "
            "FROM appointments WHERE id = :id"
        ),
        {"id": appointment_id},
    ).one()


# ---------------------------------------------------------------- the list


def test_the_list_offers_change_only_for_scheduled_appointments(
    client, db_session, doctor, patient, appointment, receptionist
):
    done = book(db_session, doctor, patient, time(10), AppointmentStatus.COMPLETED)
    gone = book(db_session, doctor, patient, time(11), AppointmentStatus.CANCELLED)

    html = client.get("/appointments").text

    assert f'href="/appointments/{appointment.id}/edit"' in html
    assert "Change the appointment of Ana Synthetic, 2027-03-01 09:00" in text_of(html)
    assert f'href="/appointments/{done.id}/edit"' not in html
    assert f'href="/appointments/{gone.id}/edit"' not in html


@pytest.mark.parametrize("role", [Role.ADMINISTRATOR, Role.DOCTOR], ids=str)
def test_administrators_see_the_action_and_doctors_do_not(client, db_session, appointment, role):
    if role is Role.ADMINISTRATOR:
        account(db_session, "synthetic.administrator", role)
    log_in(client, "synthetic.administrator" if role is Role.ADMINISTRATOR else "synthetic.doctor")

    html = client.get("/appointments").text

    assert (f"/appointments/{appointment.id}/edit" in html) is (role is Role.ADMINISTRATOR)


# ---------------------------------------------------------------- the form


def test_the_form_is_filled_with_the_appointment_as_it_is(client, appointment, receptionist):
    response = client.get(f"/appointments/{appointment.id}/edit")

    assert response.status_code == 200
    html = response.text
    page = text_of(main_of(html))
    assert "<title>Change an appointment" in html
    assert f"Patient Ana Synthetic ({appointment.patient.record_number})" in page
    assert "Booked Dr Synthetic, Monday, 2027-03-01, 09:00–09:30" in page
    assert f'<option value="{appointment.doctor_id}" selected>' in html
    assert 'value="2027-03-01"' in html
    assert 'value="09:00"' in html
    assert 'value="Synthetic follow-up"' in html
    assert "Dr Synthetic: Monday 08:00–12:00" in page
    assert f'action="/appointments/{appointment.id}/edit"' in html
    # The patient cannot be changed: it is shown, never offered.
    assert 'name="patient_id"' not in html


def test_opening_the_form_changes_nothing(client, db_session, appointment, receptionist):
    before = row(db_session, appointment.id)

    client.get(f"/appointments/{appointment.id}/edit")

    assert row(db_session, appointment.id) == before


def test_saving_a_new_slot_returns_to_the_list_with_a_confirmation(
    client, db_session, appointment, receptionist
):
    other = registered_doctor(db_session, "synthetic.doctor.two", "Dr Second")

    response = submit(
        client,
        appointment.id,
        form(appointment, doctor_id=str(other.id), start_time="11:30", reason="Synthetic review"),
    )

    assert response.status_code == 303
    assert response.headers["location"] == f"/appointments?updated={appointment.id}"
    assert row(db_session, appointment.id) == (
        other.id,
        MONDAY,
        time(11, 30),
        "Synthetic review",
        "scheduled",
    )
    html = client.get(response.headers["location"]).text
    assert (
        f"Appointment changed: Ana Synthetic ({appointment.patient.record_number}) with "
        "Dr Second on Monday, 2027-03-01, from 11:30 to 12:00. Reason: Synthetic review"
    ) in text_of(html)
    highlighted = re.search(r'<tr class="highlight">(.*?)</tr>', html, re.S).group(1)
    assert "Dr Second" in highlighted


def test_saving_without_changing_the_slot_changes_only_the_reason(
    client, db_session, appointment, receptionist
):
    response = submit(client, appointment.id, form(appointment, reason="Synthetic corrected"))

    assert response.status_code == 303
    assert row(db_session, appointment.id)[2:4] == (time(9), "Synthetic corrected")


def test_an_invalid_change_shows_the_form_again_with_every_message(
    client, db_session, doctor, patient, appointment, receptionist
):
    book(db_session, doctor, patient, time(10))
    before = row(db_session, appointment.id)

    response = submit(client, appointment.id, form(appointment, start_time="10:00", reason=" "))

    assert response.status_code == 422
    html = unescape(response.text)
    assert "<title>Error: Change an appointment" in html
    assert "The appointment was not changed. Check these fields:" in html
    assert f'<a href="#start_time">{MESSAGES["slot_taken"]}</a>' in html
    assert f'<a href="#reason">{MESSAGES["reason_missing"]}</a>' in html
    assert 'value="10:00"' in html
    assert row(db_session, appointment.id) == before


def test_an_inactive_patient_is_explained(client, db_session, patient, appointment, receptionist):
    patient.is_active = False
    db_session.commit()

    page = text_of(client.get(f"/appointments/{appointment.id}/edit").text)
    response = submit(client, appointment.id, form(appointment, reason="Synthetic corrected"))

    assert "Ana Synthetic" in page and "Inactive" in page
    assert response.status_code == 422
    html = unescape(response.text)
    assert f'<a href="#patient_id">{MESSAGES["patient_unavailable"]}</a>' in html
    assert 'id="patient_id"' in html
    assert "cancel this appointment instead" in html
    assert row(db_session, appointment.id)[3] == "Synthetic follow-up"


def test_an_inactive_doctor_is_explained_and_another_can_be_chosen(
    client, db_session, doctor, appointment, receptionist
):
    other = registered_doctor(db_session, "synthetic.doctor.two", "Dr Second")
    doctor.is_active = False
    db_session.commit()

    html = client.get(f"/appointments/{appointment.id}/edit").text
    refused = submit(client, appointment.id, form(appointment))
    moved = submit(client, appointment.id, form(appointment, doctor_id=str(other.id)))

    assert "Dr Synthetic is inactive: choose an active doctor to change this appointment." in (
        text_of(html)
    )
    assert f'<option value="{doctor.id}"' not in html
    assert refused.status_code == 422
    assert MESSAGES["doctor_unavailable"] in unescape(refused.text)
    assert moved.status_code == 303
    assert row(db_session, appointment.id)[0] == other.id


@pytest.mark.parametrize("status", [AppointmentStatus.COMPLETED, AppointmentStatus.CANCELLED])
def test_a_completed_or_cancelled_appointment_explains_why_it_cannot_be_changed(
    client, db_session, doctor, patient, receptionist, status
):
    appointment = book(db_session, doctor, patient, status=status)

    page = client.get(f"/appointments/{appointment.id}/edit")
    submitted = submit(client, appointment.id, form(appointment, start_time="11:00"))

    for response in (page, submitted):
        assert response.status_code == 409
        assert "<title>Error: Change an appointment" in response.text
        assert f'<p class="message error" role="alert">{NOT_UPDATABLE[status]}' in unescape(
            response.text
        )
        assert "<form" not in main_of(response.text)
    assert row(db_session, appointment.id)[2] == time(9)


def test_an_unknown_appointment_is_not_found(client, appointment, receptionist):
    assert client.get("/appointments/999999/edit").status_code == 404
    assert submit(client, 999999, form(appointment)).status_code == 404


def test_the_confirmation_of_the_list_is_only_for_staff(client, appointment):
    log_in(client, "synthetic.doctor")

    html = client.get(f"/appointments?updated={appointment.id}").text

    assert "Appointment changed:" not in html


# ---------------------------------------------------------------- access


def test_a_doctor_cannot_open_or_submit_the_form(client, db_session, appointment):
    log_in(client, "synthetic.doctor")

    page = client.get(f"/appointments/{appointment.id}/edit")
    submitted = submit(client, appointment.id, form(appointment, start_time="11:00"))

    for response in (page, submitted):
        assert response.status_code == 403
        assert "Your role does not have access to this page." in response.text
    assert row(db_session, appointment.id)[2] == time(9)


def test_the_form_needs_a_session(client, db_session, appointment):
    response = client.get(f"/appointments/{appointment.id}/edit")

    assert response.status_code == 401
    assert "Please log in to continue." in response.text
    assert "Ana Synthetic" not in response.text
