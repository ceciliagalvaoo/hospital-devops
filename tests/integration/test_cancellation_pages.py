"""Integration tests for the cancellation action, its confirmation page and the status display in
the appointment list (T-12.2, #94). Synthetic data only. The acceptance, slot release and access
tests of US-12 are T-12.3 (#95)."""

import re
from datetime import UTC, date, datetime, time
from html import unescape

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.appointments import NOT_CANCELLABLE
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
MONDAY = date(2027, 3, 1)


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


def token(client, path: str = "/login") -> str:
    return re.search(r'name="csrf_token" value="([^"]+)"', client.get(path).text).group(1)


def log_in(client, login: str) -> None:
    data = {"login": login, "password": PASSWORD, "csrf_token": token(client)}
    assert client.post("/login", data=data, follow_redirects=False).status_code == 303


def text_of(html: str) -> str:
    return " ".join(unescape(re.sub(r"<[^>]+>", " ", html)).split())


@pytest.fixture
def doctor(db_session) -> Doctor:
    profile = Doctor(
        account=account(db_session, "synthetic.doctor", Role.DOCTOR),
        full_name="Dr Synthetic",
        specialisation=Specialisation.NEUROLOGY,
    )
    db_session.add(profile)
    db_session.commit()
    return profile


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


def submit(client, appointment_id: int):
    path = f"/appointments/{appointment_id}/cancel"
    return client.post(
        path, data={"csrf_token": token(client, "/appointments")}, follow_redirects=False
    )


def status_of(db_session, appointment_id: int) -> str:
    return db_session.scalar(
        text("SELECT status FROM appointments WHERE id = :id"), {"id": appointment_id}
    )


# ---------------------------------------------------------------- the list


def test_the_list_offers_cancel_only_for_scheduled_appointments(
    client, db_session, doctor, patient, appointment, receptionist
):
    book(db_session, doctor, patient, time(10), AppointmentStatus.COMPLETED)
    book(db_session, doctor, patient, time(11), AppointmentStatus.CANCELLED)

    html = client.get("/appointments").text

    links = re.findall(r'href="/appointments/(\d+)/cancel"', html)
    assert links == [str(appointment.id)]
    assert (
        f'<a class="nowrap" href="/appointments/{appointment.id}/cancel">Cancel'
        '<span class="visually-hidden"> the appointment of Ana Synthetic, 2027-03-01 09:00'
        "</span></a>"
    ) in html


@pytest.mark.parametrize("role", [Role.ADMINISTRATOR, Role.DOCTOR], ids=str)
def test_administrators_see_the_action_and_doctors_do_not(client, db_session, appointment, role):
    login = "synthetic.doctor" if role is Role.DOCTOR else "synthetic.administrator"
    if role is Role.ADMINISTRATOR:
        account(db_session, login, role)
    log_in(client, login)

    html = client.get("/appointments").text

    assert (f"/appointments/{appointment.id}/cancel" in html) is (role is Role.ADMINISTRATOR)


def test_a_cancelled_appointment_shows_who_cancelled_it_and_when(
    client, db_session, doctor, patient, receptionist
):
    cancelled = book(db_session, doctor, patient, status=AppointmentStatus.CANCELLED)
    db_session.execute(
        text("UPDATE appointments SET cancelled_at = :at, cancelled_by_id = :by WHERE id = :id"),
        {"at": datetime(2026, 12, 9, 13, 5, tzinfo=UTC), "by": receptionist.id, "id": cancelled.id},
    )
    db_session.commit()

    page = text_of(client.get("/appointments").text)

    # Shown in hospital time (Europe/Zagreb: UTC+1 in winter).
    assert "Cancelled by synthetic.receptionist, 2026-12-09 14:05" in page


def test_a_cancelled_appointment_without_details_shows_only_its_status(
    client, db_session, doctor, patient, receptionist
):
    book(db_session, doctor, patient, status=AppointmentStatus.CANCELLED)

    html = client.get("/appointments").text

    assert "<td>Cancelled</td>" in html
    assert 'class="hint cancellation"' not in html


# ---------------------------------------------------------------- the confirmation page


def test_the_confirmation_page_describes_the_appointment_and_the_consequences(
    client, appointment, receptionist
):
    response = client.get(f"/appointments/{appointment.id}/cancel")

    assert response.status_code == 200
    page = text_of(response.text)
    assert "<h1>Cancel an appointment</h1>" in response.text
    assert (
        f"Patient Ana Synthetic ({appointment.patient.record_number}) Doctor Dr Synthetic "
        "Date and time Monday, 2027-03-01, 09:00–09:30 Reason Synthetic follow-up "
        "Status Scheduled"
    ) in page
    assert (
        'It stays in the list with the status "Cancelled", with your account and the time.'
    ) in page
    assert "Its slot can be booked again, for this or another patient." in page
    assert "A cancellation cannot be undone; book a new appointment if needed." in page
    assert f'<form method="post" action="/appointments/{appointment.id}/cancel">' in (response.text)
    assert '<button type="submit">Cancel appointment</button>' in response.text
    assert '<a href="/appointments">Keep the appointment</a>' in response.text


def test_opening_the_confirmation_changes_nothing(client, db_session, appointment, receptionist):
    client.get(f"/appointments/{appointment.id}/cancel")

    assert status_of(db_session, appointment.id) == "scheduled"


def test_confirming_cancels_and_returns_to_the_list_with_a_confirmation(
    client, db_session, appointment, receptionist
):
    response = submit(client, appointment.id)

    assert response.status_code == 303
    assert response.headers["location"] == f"/appointments?cancelled={appointment.id}"
    assert status_of(db_session, appointment.id) == "cancelled"
    html = client.get(response.headers["location"]).text
    assert (
        f"Appointment cancelled: Ana Synthetic ({appointment.patient.record_number}) with "
        "Dr Synthetic on Monday, 2027-03-01, from 09:00 to 09:30. The slot can be booked again."
    ) in text_of(html)
    row = re.search(r'<tr class="highlight">(.*?)</tr>', html, re.S).group(1)
    assert "Cancelled by synthetic.receptionist" in text_of(row)
    assert "/cancel" not in row


@pytest.mark.parametrize("status", [AppointmentStatus.COMPLETED, AppointmentStatus.CANCELLED])
def test_a_completed_or_cancelled_appointment_explains_why_it_cannot_be_cancelled(
    client, db_session, doctor, patient, receptionist, status
):
    appointment = book(db_session, doctor, patient, status=status)

    page = client.get(f"/appointments/{appointment.id}/cancel")
    submitted = submit(client, appointment.id)

    for response in (page, submitted):
        assert response.status_code == 409
        assert "<title>Error: Cancel an appointment" in response.text
        assert f'<p class="message error" role="alert">{NOT_CANCELLABLE[status]}' in unescape(
            response.text
        )
        assert "<form" not in response.text.split("<main", 1)[1]
    assert status_of(db_session, appointment.id) == status.value


def test_a_second_submission_explains_that_it_is_already_cancelled(
    client, db_session, appointment, receptionist
):
    assert submit(client, appointment.id).status_code == 303

    response = submit(client, appointment.id)

    assert response.status_code == 409
    assert NOT_CANCELLABLE[AppointmentStatus.CANCELLED] in response.text


def test_an_unknown_appointment_is_not_found(client, receptionist):
    assert client.get("/appointments/999999/cancel").status_code == 404
    assert submit(client, 999999).status_code == 404


def test_the_confirmation_of_the_list_is_only_for_staff(client, db_session, appointment):
    db_session.execute(
        text("UPDATE appointments SET status = 'cancelled' WHERE id = :id"), {"id": appointment.id}
    )
    db_session.commit()
    log_in(client, "synthetic.doctor")

    html = client.get(f"/appointments?cancelled={appointment.id}").text

    assert "Appointment cancelled:" not in html


# ---------------------------------------------------------------- access


def test_a_doctor_cannot_open_or_submit_the_cancellation(client, db_session, appointment):
    log_in(client, "synthetic.doctor")

    page = client.get(f"/appointments/{appointment.id}/cancel")
    submitted = submit(client, appointment.id)

    for response in (page, submitted):
        assert response.status_code == 403
        assert "Your role does not have access to this page." in response.text
    assert status_of(db_session, appointment.id) == "scheduled"


def test_the_cancellation_needs_a_session(client, db_session, appointment):
    response = client.get(f"/appointments/{appointment.id}/cancel")

    assert response.status_code == 401
    assert "Please log in to continue." in response.text
