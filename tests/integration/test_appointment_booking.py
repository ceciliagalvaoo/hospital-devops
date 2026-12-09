"""Integration tests for booking appointments through the API (T-04.3). Synthetic data only.

The acceptance, concurrency and access tests of US-04 are T-04.5 (#78).
"""

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

import app.appointments as booking_rules
import app.routes.appointments as booking_route
from app.access import NOT_AUTHENTICATED, NOT_PERMITTED
from app.appointments import (
    MESSAGES,
    BookingDetails,
    create_appointment,
    hospital_now,
)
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


def log_in(client, db_session, role: Role) -> None:
    staff = account(db_session, f"synthetic.login.{role.value}", role)
    data = {"login": staff.login, "password": PASSWORD}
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


def booking(patient, doctor, **fields) -> dict:
    return {
        "patient_id": str(patient.id),
        "doctor_id": str(doctor.id),
        "appointment_date": "2027-03-01",
        "start_time": "09:00",
        "reason": "Synthetic follow-up",
    } | fields


def book(client, data: dict):
    return client.post("/api/appointments", data=data, headers=csrf_headers(client))


def appointment_count(db_session) -> int:
    return db_session.scalar(select(func.count()).select_from(Appointment))


@pytest.mark.parametrize("role", [Role.RECEPTIONIST, Role.ADMINISTRATOR])
def test_receptionists_and_administrators_book_a_scheduled_appointment(
    client, db_session, patient, doctor, role
):
    log_in(client, db_session, role)

    response = book(client, booking(patient, doctor))

    saved = db_session.scalars(select(Appointment)).one()
    assert response.status_code == 201
    assert response.json() == {
        "id": saved.id,
        "record_number": patient.record_number,
        "patient_name": "Synthetic Patient",
        "doctor_id": doctor.id,
        "doctor_name": "Dr Synthetic",
        "appointment_date": "2027-03-01",
        "start_time": "09:00",
        "end_time": "09:30",
        "reason": "Synthetic follow-up",
        "status": "scheduled",
        "cancelled_at": None,
        "cancelled_by": None,
    }
    assert (saved.patient_id, saved.doctor_id, saved.status) == (
        patient.id,
        doctor.id,
        AppointmentStatus.SCHEDULED,
    )


def test_invalid_bookings_are_rejected_with_every_message_and_save_nothing(
    client, db_session, patient, doctor
):
    log_in(client, db_session, Role.RECEPTIONIST)
    data = booking(patient, doctor, start_time="12:00", reason="")

    response = book(client, data)

    assert response.status_code == 422
    assert response.json() == {
        "detail": "Invalid appointment data.",
        "errors": {
            "start_time": MESSAGES["outside_availability"],
            "reason": MESSAGES["reason_missing"],
        },
    }
    assert appointment_count(db_session) == 0


def test_a_booked_slot_is_refused_with_the_conflict_explained(client, db_session, patient, doctor):
    log_in(client, db_session, Role.RECEPTIONIST)
    assert book(client, booking(patient, doctor)).status_code == 201

    response = book(client, booking(patient, doctor, reason="Another synthetic reason"))

    assert response.status_code == 422
    assert response.json()["errors"] == {"start_time": MESSAGES["slot_taken"]}
    assert appointment_count(db_session) == 1


def test_a_booking_that_loses_the_slot_after_the_check_is_refused_and_rolled_back(
    client, db_session, patient, doctor, monkeypatch
):
    log_in(client, db_session, Role.RECEPTIONIST)
    assert book(client, booking(patient, doctor)).status_code == 201
    # Another booking took the slot between the check and the insert: the check sees it free.
    monkeypatch.setattr(booking_rules, "booked_slots", lambda db, doctor_id, day: [])

    response = book(client, booking(patient, doctor))

    assert response.status_code == 422
    assert response.json()["errors"] == {"start_time": MESSAGES["slot_taken"]}
    assert appointment_count(db_session) == 1
    # The transaction was rolled back, so the next booking works.
    assert book(client, booking(patient, doctor, start_time="09:30")).status_code == 201


def test_other_database_errors_are_not_reported_as_conflicts(db_session, doctor):
    details = BookingDetails(999999, doctor.id, date(2027, 3, 1), time(9), "Synthetic follow-up")

    with pytest.raises(IntegrityError, match="fk_appointments_patient_id_patients"):
        create_appointment(db_session, details)


def test_doctors_are_refused(client, db_session, patient, doctor):
    log_in(client, db_session, Role.DOCTOR)

    response = book(client, booking(patient, doctor))

    assert (response.status_code, response.json()) == (403, {"detail": NOT_PERMITTED})
    assert appointment_count(db_session) == 0


def test_booking_needs_a_session(client, db_session, patient, doctor):
    response = book(client, booking(patient, doctor))

    assert (response.status_code, response.json()) == (401, {"detail": NOT_AUTHENTICATED})
    assert appointment_count(db_session) == 0


@pytest.mark.parametrize(
    ("setting", "zone"),
    [(None, "Europe/Zagreb"), ("America/Sao_Paulo", "America/Sao_Paulo"), ("UTC", "UTC")],
    ids=["default-zagreb", "sao-paulo", "utc"],
)
def test_the_hospital_clock_follows_its_time_zone(monkeypatch, setting, zone):
    if setting is None:
        monkeypatch.delenv("HOSPITAL_TIMEZONE", raising=False)
    else:
        monkeypatch.setenv("HOSPITAL_TIMEZONE", setting)

    now = hospital_now()

    expected = datetime.now(ZoneInfo(zone)).replace(tzinfo=None)
    assert now.tzinfo is None  # local, like the appointment dates and times
    assert abs(expected - now) < timedelta(seconds=5)


def test_the_route_decides_what_has_passed_with_the_hospital_clock(
    client, db_session, patient, doctor
):
    # The fixture sets the hospital clock to NOW, 2027-02-26; Monday 2027-02-22 has passed for
    # the hospital, although it is still ahead of the machine running the tests.
    log_in(client, db_session, Role.RECEPTIONIST)

    response = book(client, booking(patient, doctor, appointment_date="2027-02-22"))

    assert response.status_code == 422
    assert response.json()["errors"] == {"appointment_date": MESSAGES["date_past"]}
