"""Integration tests for the appointments each account may see (T-05.1). Synthetic data only.

The scoping and access tests of US-05 are T-05.3 (#85).
"""

from datetime import date, time

import pytest
from fastapi.testclient import TestClient

from app.access import NOT_AUTHENTICATED
from app.appointments import NotYourAppointment, appointments_for, visible_appointment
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
from app.routes.appointments import NOT_YOUR_APPOINTMENT
from tests.csrf import csrf_headers

PASSWORD = "synthetic-password"


@pytest.fixture
def client(db_session):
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


def make_doctor(db_session, login: str, name: str) -> Doctor:
    doctor = Doctor(
        account=account(db_session, login, Role.DOCTOR),
        full_name=name,
        specialisation=Specialisation.NEUROLOGY,
    )
    db_session.add(doctor)
    db_session.commit()
    return doctor


@pytest.fixture
def people(db_session):
    """Two doctors with appointments for one patient, in mixed order and statuses."""
    patient = Patient(full_name="Synthetic Patient", date_of_birth=date(1990, 5, 17))
    db_session.add(patient)
    first = make_doctor(db_session, "synthetic.doctor.first", "Dr First")
    second = make_doctor(db_session, "synthetic.doctor.second", "Dr Second")
    rows = [
        (first, date(2027, 3, 2), time(9), AppointmentStatus.SCHEDULED),
        (second, date(2027, 3, 1), time(9), AppointmentStatus.SCHEDULED),
        (first, date(2027, 3, 1), time(14), AppointmentStatus.CANCELLED),
        (first, date(2027, 3, 1), time(8, 30), AppointmentStatus.COMPLETED),
    ]
    for doctor, day, start, status in rows:
        db_session.add(
            Appointment(
                patient=patient,
                doctor=doctor,
                appointment_date=day,
                start_time=start,
                reason="Synthetic reason",
                status=status,
            )
        )
    db_session.commit()
    return {"patient": patient, "first": first, "second": second}


def ids_of(db_session, doctor: Doctor) -> list[int]:
    return [a.id for a in db_session.query(Appointment).filter_by(doctor_id=doctor.id)]


def test_a_doctor_sees_only_their_own_appointments_by_date_and_time(db_session, people):
    listed = appointments_for(db_session, people["first"].account)

    assert [(a.appointment_date, a.start_time, a.status) for a in listed] == [
        (date(2027, 3, 1), time(8, 30), AppointmentStatus.COMPLETED),
        (date(2027, 3, 1), time(14), AppointmentStatus.CANCELLED),
        (date(2027, 3, 2), time(9), AppointmentStatus.SCHEDULED),
    ]
    assert {a.doctor_id for a in listed} == {people["first"].id}


def test_a_doctor_account_without_a_profile_sees_nothing(db_session, people):
    unlinked = account(db_session, "synthetic.doctor.unlinked", Role.DOCTOR)

    assert appointments_for(db_session, unlinked) == []
    first_id = ids_of(db_session, people["first"])[0]
    with pytest.raises(NotYourAppointment):
        visible_appointment(db_session, unlinked, first_id)


@pytest.mark.parametrize("role", [Role.RECEPTIONIST, Role.ADMINISTRATOR])
def test_receptionists_and_administrators_see_every_appointment(db_session, people, role):
    staff = account(db_session, f"synthetic.{role.value}", role)

    listed = appointments_for(db_session, staff)

    assert len(listed) == 4
    assert listed[0].appointment_date == date(2027, 3, 1)  # still by date and time


def test_the_api_lists_the_doctors_own_appointments(client, db_session, people):
    log_in(client, "synthetic.doctor.first")

    response = client.get("/api/appointments")

    body = response.json()
    assert response.status_code == 200
    assert [(a["appointment_date"], a["start_time"], a["status"]) for a in body] == [
        ("2027-03-01", "08:30", "completed"),
        ("2027-03-01", "14:00", "cancelled"),
        ("2027-03-02", "09:00", "scheduled"),
    ]
    assert {a["doctor_name"] for a in body} == {"Dr First"}


def test_a_doctor_reads_an_own_appointment_but_not_another_doctors(client, db_session, people):
    own = ids_of(db_session, people["first"])[0]
    other = ids_of(db_session, people["second"])[0]
    log_in(client, "synthetic.doctor.first")

    assert client.get(f"/api/appointments/{own}").status_code == 200
    refused = client.get(f"/api/appointments/{other}")

    assert (refused.status_code, refused.json()) == (403, {"detail": NOT_YOUR_APPOINTMENT})


def test_staff_read_any_appointment_and_unknown_ones_are_not_found(client, db_session, people):
    account(db_session, "synthetic.receptionist", Role.RECEPTIONIST)
    log_in(client, "synthetic.receptionist")
    other = ids_of(db_session, people["second"])[0]

    assert client.get(f"/api/appointments/{other}").json()["doctor_name"] == "Dr Second"
    assert client.get("/api/appointments/999999").status_code == 404


def test_reading_appointments_needs_a_session(client, people):
    response = client.get("/api/appointments")

    assert (response.status_code, response.json()) == (401, {"detail": NOT_AUTHENTICATED})
