"""Integration tests for cancelling appointments through the API (T-12.1, #93): the rule in
app/appointments.py, `POST /api/appointments/<id>/cancel` and migration 0008. Synthetic data
only. The acceptance, slot release and access tests of US-12 are T-12.3 (#95)."""

from datetime import date, datetime, time

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

import app.routes.appointments as booking_route
from app.access import NOT_AUTHENTICATED, NOT_PERMITTED
from app.appointments import NOT_CANCELLABLE, NotCancellable, cancel_appointment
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
from tests.csrf import csrf_headers

PASSWORD = "synthetic-password"
NOW = datetime(2027, 2, 26, 10, 0)  # a Friday, before the booked Monday
MONDAY = date(2027, 3, 1)


@pytest.fixture
def client(db_session, monkeypatch):
    monkeypatch.setattr(booking_route, "hospital_now", lambda: NOW)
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


@pytest.fixture
def doctor(db_session) -> Doctor:
    profile = Doctor(
        account=account(db_session, "synthetic.doctor", Role.DOCTOR),
        full_name="Dr Synthetic",
        specialisation=Specialisation.NEUROLOGY,
    )
    profile.availability = [
        AvailabilityRange(weekday=Weekday.MONDAY, start_time=time(8), end_time=time(12))
    ]
    db_session.add(profile)
    db_session.commit()
    return profile


@pytest.fixture
def patient(db_session) -> Patient:
    record = Patient(full_name="Synthetic Patient", date_of_birth=date(1990, 5, 17))
    db_session.add(record)
    db_session.commit()
    return record


def book(db_session, doctor, patient, day=MONDAY, status=AppointmentStatus.SCHEDULED):
    appointment = Appointment(
        doctor_id=doctor.id,
        patient=patient,
        appointment_date=day,
        start_time=time(9),
        reason="Synthetic follow-up",
        status=status,
    )
    db_session.add(appointment)
    db_session.commit()
    return appointment


@pytest.fixture
def appointment(db_session, doctor, patient) -> Appointment:
    return book(db_session, doctor, patient)


def cancel(client, appointment_id: int):
    return client.post(f"/api/appointments/{appointment_id}/cancel", headers=csrf_headers(client))


def row(db_session, appointment_id: int):
    return db_session.execute(
        text("SELECT status, cancelled_at, cancelled_by_id FROM appointments WHERE id = :id"),
        {"id": appointment_id},
    ).one()


# ---------------------------------------------------------------- the rule


def test_cancelling_keeps_the_appointment_with_who_cancelled_it_and_when(db_session, appointment):
    receptionist = account(db_session, "synthetic.receptionist", Role.RECEPTIONIST)
    before = db_session.scalar(text("SELECT now()"))
    db_session.commit()

    cancelled = cancel_appointment(db_session, receptionist, appointment.id)

    assert cancelled.id == appointment.id
    status, cancelled_at, cancelled_by_id = row(db_session, appointment.id)
    assert (status, cancelled_by_id) == ("cancelled", receptionist.id)
    assert cancelled_at >= before
    assert cancelled.cancelled_by.login == "synthetic.receptionist"
    assert db_session.scalar(select(Appointment).where(Appointment.id == appointment.id))


def test_a_past_scheduled_appointment_can_be_cancelled(db_session, doctor, patient):
    missed = book(db_session, doctor, patient, day=date(2026, 1, 5))  # the patient did not come
    receptionist = account(db_session, "synthetic.receptionist", Role.RECEPTIONIST)

    assert cancel_appointment(db_session, receptionist, missed.id).status is (
        AppointmentStatus.CANCELLED
    )


@pytest.mark.parametrize("status", [AppointmentStatus.COMPLETED, AppointmentStatus.CANCELLED])
def test_only_a_scheduled_appointment_can_be_cancelled(db_session, doctor, patient, status):
    appointment = book(db_session, doctor, patient, status=status)
    receptionist = account(db_session, "synthetic.receptionist", Role.RECEPTIONIST)

    with pytest.raises(NotCancellable) as refused:
        cancel_appointment(db_session, receptionist, appointment.id)

    assert refused.value.message == NOT_CANCELLABLE[status]
    assert row(db_session, appointment.id) == (status.value, None, None)


def test_an_unknown_appointment_is_none(db_session):
    receptionist = account(db_session, "synthetic.receptionist", Role.RECEPTIONIST)

    assert cancel_appointment(db_session, receptionist, 999999) is None


@pytest.mark.parametrize(
    "values",
    [{"at": "now()", "by": "NULL"}, {"at": "NULL", "by": ":staff"}],
    ids=["cancelled_at", "cancelled_by"],
)
def test_the_database_keeps_cancellation_details_only_on_a_cancelled_appointment(
    db_session, appointment, values
):
    staff = account(db_session, "synthetic.receptionist", Role.RECEPTIONIST)

    with pytest.raises(IntegrityError, match="ck_appointments_cancellation_only_when_cancelled"):
        db_session.execute(
            text(
                f"UPDATE appointments SET cancelled_at = {values['at']}, "
                f"cancelled_by_id = {values['by']} WHERE id = :id"
            ),
            {"id": appointment.id, "staff": staff.id},
        )
    db_session.rollback()


def test_a_cancelled_appointment_without_details_is_allowed(db_session, doctor, patient):
    # Appointments cancelled before US-12 (migration 0008) have no details.
    appointment = book(db_session, doctor, patient, status=AppointmentStatus.CANCELLED)

    assert row(db_session, appointment.id) == ("cancelled", None, None)


# ---------------------------------------------------------------- the API


@pytest.mark.parametrize("role", [Role.RECEPTIONIST, Role.ADMINISTRATOR], ids=str)
def test_receptionists_and_administrators_cancel_an_appointment(
    client, db_session, appointment, role
):
    account(db_session, f"synthetic.{role.value}", role)
    log_in(client, f"synthetic.{role.value}")

    response = cancel(client, appointment.id)

    assert response.status_code == 200
    body = response.json()
    assert (body["id"], body["status"], body["cancelled_by"]) == (
        appointment.id,
        "cancelled",
        f"synthetic.{role.value}",
    )
    assert body["cancelled_at"] is not None
    assert row(db_session, appointment.id).status == "cancelled"


def test_the_released_slot_can_be_booked_again(client, db_session, doctor, patient, appointment):
    account(db_session, "synthetic.receptionist", Role.RECEPTIONIST)
    log_in(client, "synthetic.receptionist")
    data = {
        "patient_id": str(patient.id),
        "doctor_id": str(doctor.id),
        "appointment_date": MONDAY.isoformat(),
        "start_time": "09:00",
        "reason": "Synthetic new booking",
    }
    assert client.post(
        "/api/appointments", data=data, headers=csrf_headers(client)
    ).status_code == (422)

    assert cancel(client, appointment.id).status_code == 200
    rebooked = client.post("/api/appointments", data=data, headers=csrf_headers(client))

    assert rebooked.status_code == 201
    assert row(db_session, appointment.id).status == "cancelled"  # the history is kept


@pytest.mark.parametrize("status", [AppointmentStatus.COMPLETED, AppointmentStatus.CANCELLED])
def test_completed_and_cancelled_appointments_are_refused_with_409(
    client, db_session, doctor, patient, status
):
    appointment = book(db_session, doctor, patient, status=status)
    account(db_session, "synthetic.receptionist", Role.RECEPTIONIST)
    log_in(client, "synthetic.receptionist")

    response = cancel(client, appointment.id)

    assert response.status_code == 409
    assert response.json() == {"detail": NOT_CANCELLABLE[status]}
    assert row(db_session, appointment.id) == (status.value, None, None)


def test_a_second_cancellation_keeps_the_first_details(client, db_session, appointment):
    account(db_session, "synthetic.receptionist", Role.RECEPTIONIST)
    account(db_session, "synthetic.administrator", Role.ADMINISTRATOR)
    log_in(client, "synthetic.receptionist")
    first = cancel(client, appointment.id).json()
    log_in(client, "synthetic.administrator")

    response = cancel(client, appointment.id)

    assert response.status_code == 409
    assert (
        client.get(f"/api/appointments/{appointment.id}").json()["cancelled_by"]
        == (first["cancelled_by"])
    )


def test_an_unknown_appointment_is_not_found(client, db_session):
    account(db_session, "synthetic.receptionist", Role.RECEPTIONIST)
    log_in(client, "synthetic.receptionist")

    assert cancel(client, 999999).status_code == 404


def test_a_doctor_cannot_cancel_even_their_own_appointment(client, db_session, appointment):
    log_in(client, "synthetic.doctor")

    response = cancel(client, appointment.id)

    assert response.status_code == 403
    assert response.json() == {"detail": NOT_PERMITTED}
    assert row(db_session, appointment.id) == ("scheduled", None, None)


def test_cancelling_needs_a_session(client, db_session, appointment):
    response = cancel(client, appointment.id)

    assert response.status_code == 401
    assert response.json() == {"detail": NOT_AUTHENTICATED}
    assert row(db_session, appointment.id) == ("scheduled", None, None)


def test_the_appointment_list_shows_who_cancelled(client, db_session, appointment):
    account(db_session, "synthetic.receptionist", Role.RECEPTIONIST)
    log_in(client, "synthetic.receptionist")
    cancel(client, appointment.id)

    [listed] = client.get("/api/appointments").json()

    assert (listed["status"], listed["cancelled_by"]) == ("cancelled", "synthetic.receptionist")
