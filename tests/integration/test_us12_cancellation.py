"""Acceptance, slot release, status transition and access tests of US-12, cancel an appointment
(T-12.3, #95).

Every case runs through both channels: the JSON API (`POST /api/appointments/<id>/cancel`,
`POST /api/appointments`) and the pages (`/appointments/<id>/cancel`, `/appointments/new`).
Concurrent requests run against the committed test database. Synthetic data only.
"""

import re
import threading
import time as clock
from datetime import date, datetime, time, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select, text
from sqlalchemy.orm import Session

import app.routes.appointment_pages as booking_pages
import app.routes.appointments as appointments_route
from app.access import NOT_PERMITTED
from app.appointments import NOT_CANCELLABLE, hospital_now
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
from tests.csrf import csrf_headers

PASSWORD = "synthetic-password"
NOW = datetime(2027, 2, 26, 10, 0)  # a Friday, before the booked Monday
MONDAY = date(2027, 3, 1)
CHANNELS = ["api", "page"]


@pytest.fixture
def client(db_session, monkeypatch):
    monkeypatch.setattr(appointments_route, "hospital_now", lambda: NOW)
    monkeypatch.setattr(booking_pages, "hospital_now", lambda: NOW)
    app.dependency_overrides[get_session] = lambda: db_session
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.pop(get_session, None)


def account(session, login: str, role: Role) -> StaffAccount:
    staff = StaffAccount(login=login, role=role)
    staff.set_password(PASSWORD)
    session.add(staff)
    session.commit()
    return staff


def log_in(client, login: str) -> None:
    data = {"login": login, "password": PASSWORD}
    assert client.post("/auth/login", data=data, headers=csrf_headers(client)).status_code == 200


def make_doctor(session, login: str) -> Doctor:
    profile = Doctor(
        account=account(session, login, Role.DOCTOR),
        full_name=f"Dr {login}",
        specialisation=Specialisation.NEUROLOGY,
    )
    profile.availability = [
        AvailabilityRange(weekday=weekday, start_time=time(8), end_time=time(12))
        for weekday in Weekday
    ]
    session.add(profile)
    session.commit()
    return profile


def make_patient(session, name: str) -> Patient:
    patient = Patient(full_name=name, date_of_birth=date(1990, 5, 17))
    session.add(patient)
    session.commit()
    return patient


def book(session, doctor_id, patient_id, day=MONDAY, status=AppointmentStatus.SCHEDULED):
    appointment = Appointment(
        doctor_id=doctor_id,
        patient_id=patient_id,
        appointment_date=day,
        start_time=time(9),
        reason="Synthetic follow-up",
        status=status,
    )
    session.add(appointment)
    session.commit()
    return appointment


def cancel(client, channel: str, appointment_id: int):
    if channel == "api":
        return client.post(
            f"/api/appointments/{appointment_id}/cancel", headers=csrf_headers(client)
        )
    token = csrf_headers(client)["X-CSRF-Token"]
    return client.post(
        f"/appointments/{appointment_id}/cancel",
        data={"csrf_token": token},
        headers={"Accept": "text/html"},
        follow_redirects=False,
    )


def assert_cancelled(response, channel: str, appointment_id: int) -> None:
    if channel == "api":
        assert response.status_code == 200
        assert response.json()["status"] == "cancelled"
    else:
        assert response.status_code == 303
        assert response.headers["location"] == f"/appointments?cancelled={appointment_id}"


def book_slot(client, channel: str, doctor, patient):
    data = {
        "patient_id": str(patient.id),
        "doctor_id": str(doctor.id),
        "appointment_date": MONDAY.isoformat(),
        "start_time": "09:00",
        "reason": "Synthetic new booking",
    }
    if channel == "api":
        return client.post("/api/appointments", data=data, headers=csrf_headers(client))
    token = csrf_headers(client)["X-CSRF-Token"]
    return client.post(
        "/appointments/new",
        data=data | {"csrf_token": token},
        headers={"Accept": "text/html"},
        follow_redirects=False,
    )


def row(session, appointment_id: int):
    return session.execute(
        text(
            "SELECT a.status, a.cancelled_at IS NOT NULL AS has_time, s.login "
            "FROM appointments a LEFT JOIN staff_accounts s ON s.id = a.cancelled_by_id "
            "WHERE a.id = :id"
        ),
        {"id": appointment_id},
    ).one()


@pytest.fixture
def doctor(db_session) -> Doctor:
    return make_doctor(db_session, "synthetic.doctor")


@pytest.fixture
def patient(db_session) -> Patient:
    return make_patient(db_session, "Ana Synthetic")


@pytest.fixture
def appointment(db_session, doctor, patient) -> Appointment:
    return book(db_session, doctor.id, patient.id)


# ---------------------------------------------------------------- criterion 1: cancelled, retained


@pytest.mark.parametrize("channel", CHANNELS)
@pytest.mark.parametrize("role", [Role.RECEPTIONIST, Role.ADMINISTRATOR], ids=str)
def test_staff_cancel_a_scheduled_appointment_and_its_record_is_retained(
    client, db_session, appointment, channel, role
):
    account(db_session, f"synthetic.{role.value}", role)
    log_in(client, f"synthetic.{role.value}")

    response = cancel(client, channel, appointment.id)

    assert_cancelled(response, channel, appointment.id)
    assert tuple(row(db_session, appointment.id)) == ("cancelled", True, f"synthetic.{role.value}")
    listed = client.get(f"/api/appointments/{appointment.id}").json()
    assert (listed["patient_name"], listed["reason"], listed["status"]) == (
        "Ana Synthetic",
        "Synthetic follow-up",
        "cancelled",
    )


@pytest.mark.parametrize("channel", CHANNELS)
def test_a_past_appointment_without_a_consultation_can_be_cancelled(
    client, db_session, doctor, patient, channel
):
    missed = book(db_session, doctor.id, patient.id, day=date(2027, 2, 22))
    account(db_session, "synthetic.receptionist", Role.RECEPTIONIST)
    log_in(client, "synthetic.receptionist")

    assert_cancelled(cancel(client, channel, missed.id), channel, missed.id)


# ---------------------------------------------------------------- criterion 2: the slot is released


@pytest.mark.parametrize("channel", CHANNELS)
def test_the_slot_of_a_cancelled_appointment_can_be_booked_again(
    client, db_session, doctor, patient, appointment, channel
):
    other = make_patient(db_session, "Bruno Synthetic")
    account(db_session, "synthetic.receptionist", Role.RECEPTIONIST)
    log_in(client, "synthetic.receptionist")
    taken = book_slot(client, channel, doctor, other)
    assert taken.status_code == 422  # the slot is held while the appointment is scheduled

    cancel(client, channel, appointment.id)
    rebooked = book_slot(client, channel, doctor, other)

    assert rebooked.status_code == (201 if channel == "api" else 303)
    slot = db_session.execute(
        text(
            "SELECT patient_id, status FROM appointments WHERE doctor_id = :d "
            "AND appointment_date = :day AND start_time = '09:00' ORDER BY id"
        ),
        {"d": doctor.id, "day": MONDAY},
    ).all()
    assert [tuple(r) for r in slot] == [(patient.id, "cancelled"), (other.id, "scheduled")]


# ---------------------------------------------------------------- criterion 3: invalid transitions


@pytest.mark.parametrize("channel", CHANNELS)
@pytest.mark.parametrize("status", [AppointmentStatus.COMPLETED, AppointmentStatus.CANCELLED])
def test_completed_and_cancelled_appointments_cannot_be_cancelled(
    client, db_session, doctor, patient, channel, status
):
    appointment = book(db_session, doctor.id, patient.id, status=status)
    account(db_session, "synthetic.receptionist", Role.RECEPTIONIST)
    log_in(client, "synthetic.receptionist")

    response = cancel(client, channel, appointment.id)

    assert response.status_code == 409
    assert NOT_CANCELLABLE[status] in (
        response.json()["detail"] if channel == "api" else response.text
    )
    assert tuple(row(db_session, appointment.id)) == (status.value, False, None)


@pytest.mark.parametrize("channel", CHANNELS)
def test_a_cancelled_appointment_cannot_be_completed_afterwards(
    client, db_session, doctor, patient, channel
):
    today = hospital_now().date()
    appointment = book(db_session, doctor.id, patient.id, day=today)
    account(db_session, "synthetic.receptionist", Role.RECEPTIONIST)
    log_in(client, "synthetic.receptionist")
    cancel(client, channel, appointment.id)
    log_in(client, "synthetic.doctor")

    recorded = client.post(
        f"/api/appointments/{appointment.id}/consultation",
        data={"visit_date": today.isoformat(), "diagnosis": "Synthetic", "notes": "Synthetic."},
        headers=csrf_headers(client) | {"Accept": "application/json"},
    )

    assert recorded.status_code == 409
    assert row(db_session, appointment.id).status == "cancelled"


# ---------------------------------------------------------------- criterion 4: doctors refused


@pytest.mark.parametrize("channel", CHANNELS)
def test_a_doctor_cannot_cancel_even_their_own_appointment(
    client, db_session, appointment, channel
):
    log_in(client, "synthetic.doctor")

    response = cancel(client, channel, appointment.id)
    page = client.get(f"/appointments/{appointment.id}/cancel", headers={"Accept": "text/html"})

    assert response.status_code == 403
    if channel == "api":
        assert response.json() == {"detail": NOT_PERMITTED}
    else:
        assert "Your role does not have access to this page." in response.text
    assert page.status_code == 403
    assert re.search(r"/appointments/\d+/cancel", client.get("/appointments").text) is None
    assert tuple(row(db_session, appointment.id)) == ("scheduled", False, None)


@pytest.mark.parametrize("channel", CHANNELS)
def test_cancelling_needs_a_session(client, db_session, appointment, channel):
    assert cancel(client, channel, appointment.id).status_code == 401
    assert row(db_session, appointment.id).status == "scheduled"


# ---------------------------------------------------------------- concurrent requests


@pytest.fixture
def committed(db_engine):
    """A doctor, a patient, a receptionist, an administrator and yesterday's scheduled
    appointment committed to the test database, for concurrent requests that each use their
    own session; deleted afterwards."""
    logins = ["synthetic.race.doctor", "synthetic.race.receptionist", "synthetic.race.admin"]
    with Session(db_engine) as session:
        doctor = make_doctor(session, logins[0])
        account(session, logins[1], Role.RECEPTIONIST)
        account(session, logins[2], Role.ADMINISTRATOR)
        patient = make_patient(session, "Synthetic Race Patient")
        yesterday = hospital_now().date() - timedelta(days=1)
        appointment = book(session, doctor.id, patient.id, day=yesterday)
        ids = {
            "doctor": doctor.id,
            "patient": patient.id,
            "appointment": appointment.id,
            "day": yesterday,
        }
    yield ids
    with Session(db_engine) as session:
        session.execute(delete(MedicalRecord).where(MedicalRecord.doctor_id == ids["doctor"]))
        session.execute(delete(Appointment).where(Appointment.doctor_id == ids["doctor"]))
        session.execute(delete(Doctor).where(Doctor.id == ids["doctor"]))
        session.execute(delete(Patient).where(Patient.id == ids["patient"]))
        session.execute(delete(StaffAccount).where(StaffAccount.login.in_(logins)))
        session.commit()


def run_together(*requests) -> list:
    responses = [None] * len(requests)

    def run(index, login, send):
        with TestClient(app) as browser:
            log_in(browser, login)
            responses[index] = send(browser)

    threads = [
        threading.Thread(target=run, args=(index, login, send))
        for index, (login, send) in enumerate(requests)
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)
    return responses


def test_a_cancellation_waits_for_a_consultation_in_progress_and_is_refused(
    db_engine, app_uses_test_database, committed, monkeypatch
):
    # The consultation locks the appointment, then the cancellation is sent while the lock is
    # held: it waits, finds the appointment completed and is refused. Both are committed.
    locked = threading.Event()
    check = appointments_route.recordable_appointment
    cancel_rule = appointments_route.cancel_appointment

    def lock_then_hold(db, account, appointment_id):
        appointment = check(db, account, appointment_id)
        locked.set()
        clock.sleep(0.5)
        return appointment

    def cancel_after_the_lock(db, account, appointment_id):
        assert locked.wait(10)
        return cancel_rule(db, account, appointment_id)

    monkeypatch.setattr(appointments_route, "recordable_appointment", lock_then_hold)
    monkeypatch.setattr(appointments_route, "cancel_appointment", cancel_after_the_lock)
    target = committed["appointment"]
    consultation = {
        "visit_date": committed["day"].isoformat(),
        "diagnosis": "Synthetic diagnosis",
        "notes": "Synthetic notes.",
    }

    recorded, cancelled = run_together(
        (
            "synthetic.race.doctor",
            lambda b: b.post(
                f"/api/appointments/{target}/consultation",
                data=consultation,
                headers=csrf_headers(b) | {"Accept": "application/json"},
            ),
        ),
        (
            "synthetic.race.receptionist",
            lambda b: b.post(f"/api/appointments/{target}/cancel", headers=csrf_headers(b)),
        ),
    )

    assert recorded.status_code == 201
    assert cancelled.status_code == 409
    assert cancelled.json() == {"detail": NOT_CANCELLABLE[AppointmentStatus.COMPLETED]}
    with Session(db_engine) as session:
        assert tuple(row(session, target)) == ("completed", False, None)
        records = session.scalar(
            select(func.count())
            .select_from(MedicalRecord)
            .where(MedicalRecord.appointment_id == target)
        )
    assert records == 1


def test_two_simultaneous_cancellations_cancel_once(
    db_engine, app_uses_test_database, committed, monkeypatch
):
    both_ready = threading.Barrier(2, timeout=10)
    cancel_rule = appointments_route.cancel_appointment

    def wait_then_cancel(db, account, appointment_id):
        both_ready.wait()
        return cancel_rule(db, account, appointment_id)

    monkeypatch.setattr(appointments_route, "cancel_appointment", wait_then_cancel)
    target = committed["appointment"]

    def send(browser):
        return browser.post(f"/api/appointments/{target}/cancel", headers=csrf_headers(browser))

    responses = run_together(("synthetic.race.receptionist", send), ("synthetic.race.admin", send))

    assert sorted(response.status_code for response in responses) == [200, 409]
    winner = next(r for r in responses if r.status_code == 200).json()["cancelled_by"]
    with Session(db_engine) as session:
        assert tuple(row(session, target)) == ("cancelled", True, winner)
