"""Acceptance, concurrency and access tests of US-04, schedule an appointment (T-04.5, #78).

Bookings go through the JSON API (`POST /api/appointments`); the booking page arrives with
T-04.4 (#77), which adds its own channel. The concurrency test commits its data and sends two
real requests at the same time, each with its own database session; it deletes its data
afterwards. Synthetic data only.
"""

import threading
from datetime import date, datetime, time

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

import app.appointments as booking_rules
import app.routes.appointments as booking_route
from app.access import NOT_AUTHENTICATED, NOT_PERMITTED
from app.appointments import MESSAGES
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
NOW = datetime(2027, 2, 26, 10, 0)  # the hospital clock: Friday, before the booked Monday
MONDAY = "2027-03-01"


@pytest.fixture
def hospital_clock(monkeypatch):
    monkeypatch.setattr(booking_route, "hospital_now", lambda: NOW)


@pytest.fixture
def client(db_session, hospital_clock):
    app.dependency_overrides[get_session] = lambda: db_session
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.pop(get_session, None)


def account(db_session, login: str, role: Role, active: bool = True) -> StaffAccount:
    staff = StaffAccount(login=login, role=role, is_active=active)
    staff.set_password(PASSWORD)
    db_session.add(staff)
    db_session.commit()
    return staff


def log_in(client, login: str) -> None:
    data = {"login": login, "password": PASSWORD}
    assert client.post("/auth/login", data=data, headers=csrf_headers(client)).status_code == 200


def make_doctor(db_session, login: str, active: bool = True) -> Doctor:
    doctor = Doctor(
        account=account(db_session, login, Role.DOCTOR),
        full_name="Dr Synthetic",
        specialisation=Specialisation.NEUROLOGY,
        is_active=active,
    )
    doctor.availability = [
        AvailabilityRange(weekday=Weekday.MONDAY, start_time=time(8), end_time=time(12)),
        AvailabilityRange(weekday=Weekday.MONDAY, start_time=time(14), end_time=time(18)),
    ]
    db_session.add(doctor)
    db_session.commit()
    return doctor


def make_patient(db_session, name: str = "Synthetic Patient", active: bool = True) -> Patient:
    patient = Patient(full_name=name, date_of_birth=date(1990, 5, 17), is_active=active)
    db_session.add(patient)
    db_session.commit()
    return patient


@pytest.fixture
def doctor(db_session) -> Doctor:
    return make_doctor(db_session, "synthetic.doctor")


@pytest.fixture
def patient(db_session) -> Patient:
    return make_patient(db_session)


@pytest.fixture
def receptionist(client, db_session) -> StaffAccount:
    staff = account(db_session, "synthetic.receptionist", Role.RECEPTIONIST)
    log_in(client, staff.login)
    return staff


def booking(patient, doctor, **fields) -> dict:
    return {
        "patient_id": str(patient.id),
        "doctor_id": str(doctor.id),
        "appointment_date": MONDAY,
        "start_time": "09:00",
        "reason": "Synthetic follow-up",
    } | fields


def book(client, data: dict):
    return client.post("/api/appointments", data=data, headers=csrf_headers(client))


def stored(db_session) -> list[tuple]:
    db_session.expire_all()
    rows = db_session.scalars(select(Appointment).order_by(Appointment.id))
    return [(a.patient_id, a.doctor_id, a.start_time, a.status) for a in rows]


# ---------------------------------------------------------------- criterion 1: scheduled


@pytest.mark.parametrize("role", [Role.RECEPTIONIST, Role.ADMINISTRATOR], ids=str)
def test_a_valid_booking_creates_a_scheduled_appointment(client, db_session, patient, doctor, role):
    staff = account(db_session, f"synthetic.{role.value}", role)
    log_in(client, staff.login)

    response = book(client, booking(patient, doctor))

    assert response.status_code == 201
    assert response.json()["status"] == "scheduled"
    assert stored(db_session) == [(patient.id, doctor.id, time(9), AppointmentStatus.SCHEDULED)]


# ---------------------------------------------------------------- criterion 2: conflicts


def test_a_second_booking_of_the_same_doctor_and_slot_is_refused_and_explained(
    client, db_session, receptionist, patient, doctor
):
    other_patient = make_patient(db_session, "Another Synthetic Patient")
    assert book(client, booking(patient, doctor)).status_code == 201

    response = book(client, booking(other_patient, doctor, reason="Another reason"))

    assert response.status_code == 422
    assert response.json()["errors"] == {"start_time": MESSAGES["slot_taken"]}
    assert "already has an appointment at this date and time" in MESSAGES["slot_taken"]
    assert len(stored(db_session)) == 1


def test_the_same_slot_is_free_for_another_doctor_and_the_next_slot_is_free(
    client, db_session, receptionist, patient, doctor
):
    other_doctor = make_doctor(db_session, "synthetic.doctor.other")
    assert book(client, booking(patient, doctor)).status_code == 201

    assert book(client, booking(patient, other_doctor)).status_code == 201
    assert book(client, booking(patient, doctor, start_time="09:30")).status_code == 201
    assert len(stored(db_session)) == 3


@pytest.mark.parametrize("status", [AppointmentStatus.CANCELLED, AppointmentStatus.COMPLETED])
def test_a_slot_released_by_a_cancelled_or_completed_appointment_can_be_booked(
    client, db_session, receptionist, patient, doctor, status
):
    assert book(client, booking(patient, doctor)).status_code == 201
    first = db_session.scalars(select(Appointment)).one()
    first.status = status
    db_session.commit()

    assert book(client, booking(patient, doctor)).status_code == 201


@pytest.fixture
def committed(db_engine):
    """A doctor, a patient and two receptionists committed to the test database, for the
    concurrent requests that each use their own session; deleted afterwards."""
    with Session(db_engine) as session:
        doctor = make_doctor(session, "synthetic.concurrent.doctor")
        patient = make_patient(session, "Synthetic Concurrent Patient")
        logins = ["synthetic.concurrent.one", "synthetic.concurrent.two"]
        for login in logins:
            account(session, login, Role.RECEPTIONIST)
        ids = {"doctor": doctor.id, "patient": patient.id, "logins": logins}
    yield ids
    with Session(db_engine) as session:
        session.execute(delete(Appointment).where(Appointment.doctor_id == ids["doctor"]))
        session.execute(delete(Doctor).where(Doctor.id == ids["doctor"]))
        session.execute(delete(Patient).where(Patient.id == ids["patient"]))
        logins = [*ids["logins"], "synthetic.concurrent.doctor"]
        session.execute(delete(StaffAccount).where(StaffAccount.login.in_(logins)))
        session.commit()


def test_two_concurrent_bookings_of_one_slot_create_one_appointment(
    db_engine, app_uses_test_database, hospital_clock, committed, monkeypatch
):
    # Both requests read the slot as free before either saves it: the database index
    # decides, and the losing request is refused with the conflict message.
    both_checked = threading.Barrier(2, timeout=10)
    read_slots = booking_rules.booked_slots

    def booked_slots_then_wait(db, doctor_id, day):
        slots = read_slots(db, doctor_id, day)
        both_checked.wait()
        return slots

    monkeypatch.setattr(booking_rules, "booked_slots", booked_slots_then_wait)
    data = {
        "patient_id": str(committed["patient"]),
        "doctor_id": str(committed["doctor"]),
        "appointment_date": MONDAY,
        "start_time": "09:00",
        "reason": "Synthetic concurrent booking",
    }
    responses = {}

    def request(login: str) -> None:
        with TestClient(app) as browser:
            log_in(browser, login)
            responses[login] = book(browser, data)

    threads = [threading.Thread(target=request, args=(login,)) for login in committed["logins"]]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)

    statuses = sorted(response.status_code for response in responses.values())
    assert statuses == [201, 422]
    refused = next(r for r in responses.values() if r.status_code == 422)
    assert refused.json()["errors"] == {"start_time": MESSAGES["slot_taken"]}
    with Session(db_engine) as session:
        count = session.scalar(
            select(func.count())
            .select_from(Appointment)
            .where(Appointment.doctor_id == committed["doctor"])
        )
    assert count == 1


# ---------------------------------------------------------------- criterion 3: refused bookings


def test_an_inactive_patient_is_refused(client, db_session, receptionist, doctor):
    inactive = make_patient(db_session, active=False)

    response = book(client, booking(inactive, doctor))

    assert response.status_code == 422
    assert response.json()["errors"] == {"patient_id": MESSAGES["patient_unavailable"]}
    assert stored(db_session) == []


def test_an_inactive_doctor_is_refused(client, db_session, receptionist, patient):
    inactive = make_doctor(db_session, "synthetic.doctor.inactive", active=False)

    response = book(client, booking(patient, inactive))

    assert response.status_code == 422
    assert response.json()["errors"] == {"doctor_id": MESSAGES["doctor_unavailable"]}
    assert stored(db_session) == []


@pytest.mark.parametrize(
    "fields",
    [
        {"start_time": "07:30"},
        {"start_time": "12:00"},
        {"start_time": "13:30"},
        {"start_time": "18:00"},
        {"appointment_date": "2027-03-02"},
    ],
    ids=["before-the-morning", "where-the-morning-ends", "lunch", "after-the-day", "tuesday"],
)
def test_a_slot_outside_the_availability_is_refused(
    client, db_session, receptionist, patient, doctor, fields
):
    response = book(client, booking(patient, doctor, **fields))

    assert response.status_code == 422
    assert response.json()["errors"] == {"start_time": MESSAGES["outside_availability"]}
    assert stored(db_session) == []


@pytest.mark.parametrize("start", ["08:00", "11:30", "14:00", "17:30"])
def test_the_first_and_last_slots_of_each_range_can_be_booked(
    client, db_session, receptionist, patient, doctor, start
):
    assert book(client, booking(patient, doctor, start_time=start)).status_code == 201


def test_a_past_slot_is_refused(client, db_session, receptionist, patient, doctor):
    response = book(client, booking(patient, doctor, appointment_date="2027-02-22"))

    assert response.status_code == 422
    assert response.json()["errors"] == {"appointment_date": MESSAGES["date_past"]}


# ---------------------------------------------------------------- denied access


def test_doctors_cannot_book_even_their_own_appointments(client, db_session, patient, doctor):
    log_in(client, "synthetic.doctor")

    response = book(client, booking(patient, doctor))

    assert (response.status_code, response.json()) == (403, {"detail": NOT_PERMITTED})
    assert stored(db_session) == []


def test_booking_without_a_session_is_refused(client, db_session, patient, doctor):
    response = book(client, booking(patient, doctor))

    assert (response.status_code, response.json()) == (401, {"detail": NOT_AUTHENTICATED})
    assert stored(db_session) == []


def test_a_deactivated_receptionist_can_no_longer_book(
    client, db_session, receptionist, patient, doctor
):
    receptionist.is_active = False
    db_session.commit()

    response = book(client, booking(patient, doctor))

    assert response.status_code == 401
    assert stored(db_session) == []


# ---------------------------------------------------------------- US-13: appointments retained


def test_a_doctor_update_keeps_the_doctors_existing_appointments(
    client, db_session, patient, doctor
):
    # US-13 (docs/sprints/sprint-3.md §1.5): availability changes apply to new bookings;
    # existing appointments are retained and not cancelled.
    administrator = account(db_session, "synthetic.administrator", Role.ADMINISTRATOR)
    log_in(client, administrator.login)
    assert book(client, booking(patient, doctor)).status_code == 201
    changes = {
        "full_name": "Dr Synthetic Updated",
        "specialisation": "cardiology",
        "weekday": ["1"],
        "start_time": ["08:00"],
        "end_time": ["12:00"],
    }  # Monday removed: Tuesday only

    update = client.post(f"/api/doctors/{doctor.id}", data=changes, headers=csrf_headers(client))

    assert update.status_code == 200
    assert stored(db_session) == [(patient.id, doctor.id, time(9), AppointmentStatus.SCHEDULED)]
    new_monday = book(client, booking(patient, doctor, start_time="10:00"))
    assert new_monday.json()["errors"] == {"start_time": MESSAGES["outside_availability"]}
