"""Acceptance tests of US-16, deactivate a doctor: the doctor's historical appointments and
records are retained, and new bookings with the doctor are refused (T-16.4, #70).

Every case runs after a deactivation through the JSON API and through the confirmation page.
Bookings are tried through the API (`POST /api/appointments`) and the booking form
(`POST /appointments/new`), by a receptionist and an administrator. Synthetic data only; the
hospital clock is fixed.
"""

import re
from datetime import date, datetime, time

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.appointments import MESSAGES
from app.db import get_session
from app.main import app
from app.models import (
    Appointment,
    AppointmentStatus,
    AvailabilityRange,
    Doctor,
    MedicalRecord,
    Patient,
    Role,
    Specialisation,
    StaffAccount,
    Weekday,
)
from app.routes import appointment_pages, appointments, doctor_pages
from tests.csrf import csrf_headers

PASSWORD = "synthetic-password"
HTML = {"Accept": "text/html"}
JSON = {"Accept": "application/json"}
CHANNELS = ["api", "page"]
NOW = datetime(2027, 2, 26, 10, 0)  # the hospital clock: Friday 26 February 2027
TODAY = NOW.date()
PAST_MONDAY = date(2027, 2, 15)
NEXT_MONDAY = date(2027, 3, 1)


@pytest.fixture
def client(db_session, monkeypatch):
    for module in (appointments, appointment_pages, doctor_pages):
        monkeypatch.setattr(module, "hospital_now", lambda: NOW)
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


def registered_doctor(db_session, login: str, name: str) -> Doctor:
    profile = Doctor(
        account=account(db_session, login, Role.DOCTOR),
        full_name=name,
        specialisation=Specialisation.CARDIOLOGY,
    )
    profile.availability = [
        AvailabilityRange(weekday=day, start_time=time(8), end_time=time(12))
        for day in (Weekday.MONDAY, Weekday.FRIDAY)
    ]
    db_session.add(profile)
    db_session.commit()
    return profile


def appointment(db_session, patient, doctor, day, hour, status=AppointmentStatus.SCHEDULED):
    booked = Appointment(
        patient=patient,
        doctor=doctor,
        appointment_date=day,
        start_time=time(hour),
        reason=f"Synthetic reason {day} {hour}",
        status=status,
    )
    db_session.add(booked)
    db_session.commit()
    return booked


@pytest.fixture
def clinic(db_session) -> dict:
    """A doctor with a history: a completed appointment with its record, a cancelled one, one
    scheduled today and one scheduled next week; and another active doctor."""
    doctor = registered_doctor(db_session, "synthetic.doctor", "Dr Synthetic Target")
    other = registered_doctor(db_session, "synthetic.doctor.other", "Dr Synthetic Other")
    patient = Patient(full_name="Synthetic Patient", date_of_birth=date(1990, 5, 17))
    completed = appointment(
        db_session, patient, doctor, PAST_MONDAY, 9, AppointmentStatus.COMPLETED
    )
    db_session.add(
        MedicalRecord(
            appointment_id=completed.id,
            patient=patient,
            doctor=doctor,
            visit_date=PAST_MONDAY,
            diagnosis="Synthetic diagnosis",
            notes="Synthetic notes",
        )
    )
    db_session.commit()
    return {
        "doctor": doctor,
        "other": other,
        "patient": patient,
        "completed": completed,
        "cancelled": appointment(
            db_session, patient, doctor, PAST_MONDAY, 10, AppointmentStatus.CANCELLED
        ),
        "today": appointment(db_session, patient, doctor, TODAY, 11),
        "next_week": appointment(db_session, patient, doctor, NEXT_MONDAY, 9),
    }


def deactivate(db_session, doctor: Doctor, channel: str) -> None:
    administrator = account(db_session, f"synthetic.administrator.{channel}", Role.ADMINISTRATOR)
    with browser() as admin:
        log_in(admin, administrator.login)
        headers = csrf_headers(admin)
        if channel == "api":
            url = f"/api/doctors/{doctor.id}/deactivate"
            assert admin.post(url, headers=headers | JSON).status_code == 200
        else:
            url = f"/doctors/{doctor.id}/deactivate"
            response = admin.post(url, headers=headers | HTML, follow_redirects=False)
            assert response.status_code == 303
    db_session.expire_all()
    assert not doctor.is_active


def history(db_session, doctor: Doctor) -> list[tuple]:
    """Every appointment of the doctor and its record, as the database holds them."""
    db_session.expire_all()
    rows = db_session.execute(
        select(Appointment, MedicalRecord)
        .outerjoin(MedicalRecord, MedicalRecord.appointment_id == Appointment.id)
        .where(Appointment.doctor_id == doctor.id)
        .order_by(Appointment.id)
    ).all()
    return [
        (
            item.id,
            item.patient_id,
            item.appointment_date,
            item.start_time,
            item.reason,
            item.status,
            record and (record.visit_date, record.diagnosis, record.notes),
        )
        for item, record in rows
    ]


def text_of(html: str) -> str:
    return " ".join(re.sub(r"<[^>]+>", " ", html).split())


def appointment_count(db_session) -> int:
    return db_session.scalar(select(func.count()).select_from(Appointment))


# ---------------------------------------------------------------- the history is retained


@pytest.mark.parametrize("channel", CHANNELS)
def test_every_appointment_and_record_of_the_doctor_is_retained(
    db_session, client, clinic, channel
):
    before = history(db_session, clinic["doctor"])
    assert len(before) == 4

    deactivate(db_session, clinic["doctor"], channel)

    # Past, cancelled and scheduled appointments, with the record, exactly as they were:
    # deactivation cancels nothing and deletes nothing.
    assert history(db_session, clinic["doctor"]) == before


@pytest.mark.parametrize("channel", CHANNELS)
def test_the_reception_still_sees_the_appointments_of_the_inactive_doctor(
    db_session, client, clinic, channel
):
    deactivate(db_session, clinic["doctor"], channel)
    log_in(client, account(db_session, "synthetic.receptionist", Role.RECEPTIONIST).login)

    listed = client.get("/api/appointments", headers=JSON).json()
    page = client.get("/appointments", headers=HTML).text

    ids = {clinic[key].id for key in ("completed", "cancelled", "today", "next_week")}
    assert ids <= {item["id"] for item in listed}
    rows = re.findall(r"<tr[^>]*>\s*<td.*?</tr>", page, re.S)
    marked = [row for row in rows if "Dr Synthetic Target" in row]
    assert len(marked) == 4
    assert all('<span class="status-inactive">Inactive</span>' in row for row in marked)


@pytest.mark.parametrize("channel", CHANNELS)
def test_the_inactive_doctor_still_reads_and_completes_their_appointments(
    db_session, client, clinic, channel
):
    deactivate(db_session, clinic["doctor"], channel)
    log_in(client, "synthetic.doctor")
    patient = clinic["patient"]

    own = {item["id"] for item in client.get("/api/appointments", headers=JSON).json()}
    assert own == {clinic[key].id for key in ("completed", "cancelled", "today", "next_week")}
    assert client.get(f"/records/patients/{patient.id}", headers=HTML).status_code == 200
    history_page = client.get(f"/records/patients/{patient.id}/history", headers=HTML)
    assert "Synthetic diagnosis" in history_page.text

    recorded = client.post(
        f"/api/appointments/{clinic['today'].id}/consultation",
        data={"visit_date": TODAY.isoformat(), "diagnosis": "Synthetic", "notes": "Synthetic"},
        headers=csrf_headers(client) | JSON,
    )
    assert recorded.status_code == 201
    db_session.expire_all()
    assert clinic["today"].status is AppointmentStatus.COMPLETED


@pytest.mark.parametrize("channel", CHANNELS)
def test_other_doctors_still_read_the_inactive_doctors_records(db_session, client, clinic, channel):
    appointment(db_session, clinic["patient"], clinic["other"], NEXT_MONDAY, 10)
    deactivate(db_session, clinic["doctor"], channel)
    log_in(client, "synthetic.doctor.other")

    page = text_of(
        client.get(f"/records/patients/{clinic['patient'].id}/history", headers=HTML).text
    )

    assert "Synthetic diagnosis" in page
    assert "Dr Synthetic Target" in page


@pytest.mark.parametrize("channel", CHANNELS)
def test_the_reception_can_still_cancel_a_scheduled_appointment_of_the_inactive_doctor(
    db_session, client, clinic, channel
):
    deactivate(db_session, clinic["doctor"], channel)
    log_in(client, account(db_session, "synthetic.receptionist", Role.RECEPTIONIST).login)

    response = client.post(
        f"/api/appointments/{clinic['next_week'].id}/cancel", headers=csrf_headers(client) | JSON
    )

    assert response.status_code == 200
    db_session.expire_all()
    assert clinic["next_week"].status is AppointmentStatus.CANCELLED


# ---------------------------------------------------------------- new bookings are refused


def book(client, channel: str, data: dict):
    headers = csrf_headers(client)
    if channel == "api":
        return client.post("/api/appointments", data=data, headers=headers | JSON)
    token = re.search(
        r'name="csrf_token" value="([^"]+)"', client.get("/appointments/new", headers=HTML).text
    ).group(1)
    return client.post(
        "/appointments/new",
        data=data | {"csrf_token": token},
        headers=HTML,
        follow_redirects=False,
    )


def booking(clinic: dict, doctor: Doctor, hour: str = "10:00") -> dict:
    return {
        "patient_id": str(clinic["patient"].id),
        "doctor_id": str(doctor.id),
        "appointment_date": NEXT_MONDAY.isoformat(),
        "start_time": hour,
        "reason": "Synthetic follow-up",
    }


@pytest.mark.parametrize("deactivated_by", CHANNELS)
@pytest.mark.parametrize("booked_through", CHANNELS)
@pytest.mark.parametrize("role", [Role.RECEPTIONIST, Role.ADMINISTRATOR], ids=str)
def test_a_new_booking_with_the_inactive_doctor_is_refused(
    db_session, client, clinic, deactivated_by, booked_through, role
):
    log_in(client, account(db_session, f"synthetic.{role.value}.booker", role).login)
    # The same request is valid while the doctor is active: only the status refuses it.
    assert book(client, booked_through, booking(clinic, clinic["doctor"], "10:00")).status_code in (
        201,
        303,
    )
    deactivate(db_session, clinic["doctor"], deactivated_by)
    count = appointment_count(db_session)

    response = book(client, booked_through, booking(clinic, clinic["doctor"], "10:30"))

    assert response.status_code == 422
    if booked_through == "api":
        assert response.json()["errors"] == {"doctor_id": MESSAGES["doctor_unavailable"]}
    else:
        assert MESSAGES["doctor_unavailable"] in response.text
    assert appointment_count(db_session) == count


@pytest.mark.parametrize("channel", CHANNELS)
def test_a_slot_released_by_a_cancellation_cannot_be_rebooked_with_the_inactive_doctor(
    db_session, client, clinic, channel
):
    log_in(client, account(db_session, "synthetic.receptionist", Role.RECEPTIONIST).login)
    url = f"/api/appointments/{clinic['next_week'].id}/cancel"
    assert client.post(url, headers=csrf_headers(client) | JSON).status_code == 200
    deactivate(db_session, clinic["doctor"], channel)

    response = book(client, "api", booking(clinic, clinic["doctor"], "09:00"))

    assert response.status_code == 422
    assert response.json()["errors"] == {"doctor_id": MESSAGES["doctor_unavailable"]}


@pytest.mark.parametrize("channel", CHANNELS)
def test_other_doctors_can_still_be_booked(db_session, client, clinic, channel):
    deactivate(db_session, clinic["doctor"], channel)
    log_in(client, account(db_session, "synthetic.receptionist", Role.RECEPTIONIST).login)

    response = book(client, "api", booking(clinic, clinic["other"], "11:00"))

    assert response.status_code == 201


@pytest.mark.parametrize("channel", CHANNELS)
def test_the_booking_form_no_longer_offers_the_inactive_doctor(db_session, client, clinic, channel):
    log_in(client, account(db_session, "synthetic.receptionist", Role.RECEPTIONIST).login)
    assert "Dr Synthetic Target" in client.get("/appointments/new", headers=HTML).text

    deactivate(db_session, clinic["doctor"], channel)
    form = client.get("/appointments/new", headers=HTML).text

    doctors = re.search(r'<select id="doctor_id".*?</select>', form, re.S).group(0)
    assert f'value="{clinic["doctor"].id}"' not in doctors
    assert "Dr Synthetic Other" in doctors
    # Nor in the doctors' weekly availability shown next to the form.
    assert "Dr Synthetic Target" not in form
