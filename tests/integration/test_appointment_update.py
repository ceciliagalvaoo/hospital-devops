"""Integration tests for updating appointments through the API (T-11.1, #88): the rule in
app/appointments.py and `POST /api/appointments/<id>`. Synthetic data only. The acceptance and
access tests of US-11 are T-11.3 (#90)."""

from datetime import date, datetime, time

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

import app.appointments as booking_rules
import app.routes.appointments as booking_route
from app.access import NOT_AUTHENTICATED, NOT_PERMITTED
from app.appointments import (
    MESSAGES,
    NOT_UPDATABLE,
    InvalidBooking,
    NotUpdatable,
    update_appointment,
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
MONDAY = date(2027, 3, 1)
NEXT_MONDAY = date(2027, 3, 8)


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
    record = Patient(full_name="Synthetic Patient", date_of_birth=date(1990, 5, 17))
    db_session.add(record)
    db_session.commit()
    return record


def book(db_session, doctor, patient, hour=9, status=AppointmentStatus.SCHEDULED, day=MONDAY):
    appointment = Appointment(
        doctor_id=doctor.id,
        patient=patient,
        appointment_date=day,
        start_time=time(hour),
        reason="Synthetic follow-up",
        status=status,
    )
    db_session.add(appointment)
    db_session.commit()
    return appointment


@pytest.fixture
def appointment(db_session, doctor, patient) -> Appointment:
    return book(db_session, doctor, patient)


def change(appointment, **fields) -> dict[str, str]:
    """The update form of the appointment as it is, with ``fields`` changed."""
    return {
        "doctor_id": str(appointment.doctor_id),
        "appointment_date": appointment.appointment_date.isoformat(),
        "start_time": appointment.start_time.isoformat("minutes"),
        "reason": appointment.reason,
    } | fields


def update(db_session, appointment, now=NOW, **fields):
    form = change(appointment, **fields)
    return update_appointment(
        db_session,
        appointment.id,
        form["doctor_id"],
        form["appointment_date"],
        form["start_time"],
        form["reason"],
        now,
    )


def stored(db_session, appointment_id: int) -> tuple:
    db_session.expire_all()
    item = db_session.get(Appointment, appointment_id)
    return (item.patient_id, item.doctor_id, item.appointment_date, item.start_time, item.reason)


# ---------------------------------------------------------------- the rule


def test_an_update_changes_the_slot_and_reason_and_keeps_the_patient(
    db_session, doctor, patient, appointment
):
    other = registered_doctor(db_session, "synthetic.doctor.two", "Dr Synthetic Two")

    updated = update(
        db_session,
        appointment,
        doctor_id=str(other.id),
        appointment_date=NEXT_MONDAY.isoformat(),
        start_time="10:30",
        reason="Synthetic second opinion",
    )

    assert (updated.id, updated.status) == (appointment.id, AppointmentStatus.SCHEDULED)
    assert stored(db_session, appointment.id) == (
        patient.id,
        other.id,
        NEXT_MONDAY,
        time(10, 30),
        "Synthetic second opinion",
    )
    assert updated.patient.full_name == "Synthetic Patient"


def test_an_unchanged_slot_does_not_conflict_with_itself(db_session, patient, appointment):
    update(db_session, appointment, reason="Synthetic corrected reason")

    assert stored(db_session, appointment.id)[1:] == (
        appointment.doctor_id,
        MONDAY,
        time(9),
        "Synthetic corrected reason",
    )


def test_an_unchanged_slot_is_kept_when_the_availability_changed_or_its_time_passed(
    db_session, doctor, appointment
):
    doctor.availability = [
        AvailabilityRange(weekday=Weekday.TUESDAY, start_time=time(8), end_time=time(12))
    ]
    db_session.commit()

    after_the_slot = datetime(2027, 3, 1, 9, 30)
    update(db_session, appointment, now=after_the_slot, reason="Synthetic corrected reason")

    assert stored(db_session, appointment.id)[-1] == "Synthetic corrected reason"
    with pytest.raises(InvalidBooking) as refused:
        update(db_session, appointment, start_time="10:00")
    assert refused.value.errors == {"start_time": MESSAGES["outside_availability"]}


def test_moving_to_the_slot_it_already_has_on_another_day_is_checked(
    db_session, doctor, patient, appointment
):
    """Only the appointment itself is set apart: another appointment of the doctor at the same
    time, on the new day, holds the slot."""
    book(db_session, doctor, patient, day=NEXT_MONDAY)

    with pytest.raises(InvalidBooking) as refused:
        update(db_session, appointment, appointment_date=NEXT_MONDAY.isoformat())

    assert refused.value.errors == {"start_time": MESSAGES["slot_taken"]}


@pytest.mark.parametrize(
    ("fields", "errors"),
    [
        ({"start_time": "10:00"}, {"start_time": MESSAGES["slot_taken"]}),
        ({"start_time": "12:00"}, {"start_time": MESSAGES["outside_availability"]}),
        ({"appointment_date": "2027-02-22"}, {"appointment_date": MESSAGES["date_past"]}),
        ({"appointment_date": "2027-02-26", "start_time": "09:30"}, None),
        ({"start_time": "9:15"}, {"start_time": MESSAGES["time_invalid"]}),
        ({"doctor_id": "999999"}, {"doctor_id": MESSAGES["doctor_unavailable"]}),
        ({"reason": "  "}, {"reason": MESSAGES["reason_missing"]}),
    ],
    ids=["slot taken", "outside", "past date", "past time", "bad time", "no doctor", "no reason"],
)
def test_an_invalid_change_is_refused_and_nothing_changes(
    db_session, doctor, patient, appointment, fields, errors
):
    book(db_session, doctor, patient, hour=10)
    doctor.availability.append(
        AvailabilityRange(weekday=Weekday.FRIDAY, start_time=time(8), end_time=time(12))
    )
    db_session.commit()
    before = stored(db_session, appointment.id)

    with pytest.raises(InvalidBooking) as refused:
        update(db_session, appointment, **fields)

    assert refused.value.errors == (errors or {"start_time": MESSAGES["time_past"]})
    assert stored(db_session, appointment.id) == before


def test_an_invalid_change_releases_the_lock_on_the_appointment(db_session, appointment):
    """The appointment row is locked while the change is checked, like a consultation locks it;
    a refused change ends the transaction, so the lock is not held until the request ends."""
    with pytest.raises(InvalidBooking):
        update(db_session, appointment, start_time="12:00")

    assert not db_session.in_transaction()


@pytest.mark.parametrize("who", ["patient", "doctor"])
def test_an_inactive_patient_or_doctor_is_refused(db_session, doctor, patient, appointment, who):
    {"patient": patient, "doctor": doctor}[who].is_active = False
    db_session.commit()

    with pytest.raises(InvalidBooking) as refused:
        update(db_session, appointment, reason="Synthetic corrected reason")

    key = f"{who}_id"
    assert refused.value.errors == {key: MESSAGES[f"{who}_unavailable"]}
    assert stored(db_session, appointment.id)[-1] == "Synthetic follow-up"


@pytest.mark.parametrize("status", [AppointmentStatus.COMPLETED, AppointmentStatus.CANCELLED])
def test_only_a_scheduled_appointment_can_be_updated(db_session, doctor, patient, status):
    done = book(db_session, doctor, patient, status=status)

    with pytest.raises(NotUpdatable) as refused:
        update(db_session, done, reason="Synthetic corrected reason")

    assert refused.value.message == NOT_UPDATABLE[status]
    assert stored(db_session, done.id)[-1] == "Synthetic follow-up"


def test_an_unknown_appointment_is_none(db_session):
    assert update_appointment(db_session, 999999, "1", "2027-03-01", "09:00", "x", NOW) is None


def test_a_slot_taken_at_the_same_moment_is_refused_by_the_database(
    db_session, doctor, patient, appointment, monkeypatch
):
    """Another booking takes the slot after the rules checked it: the partial unique index
    refuses the change, reported like a conflict, and the appointment keeps its slot."""
    book(db_session, doctor, patient, hour=10)
    monkeypatch.setattr(booking_rules, "booked_slots", lambda db, doctor_id, day: [])

    with pytest.raises(InvalidBooking) as refused:
        update(db_session, appointment, start_time="10:00")

    assert refused.value.errors == {"start_time": MESSAGES["slot_taken"]}
    assert stored(db_session, appointment.id)[3] == time(9)


def test_a_database_error_other_than_the_slot_is_not_hidden(
    db_session, doctor, patient, appointment, monkeypatch
):
    monkeypatch.setattr(
        booking_rules, "validate_booking", lambda *args, **kwargs: _details(doctor_id=999999)
    )

    with pytest.raises(IntegrityError, match="fk_appointments_doctor_id_doctors"):
        update(db_session, appointment)


def _details(doctor_id: int):
    return booking_rules.BookingDetails(0, doctor_id, MONDAY, time(9), "Synthetic follow-up")


# ---------------------------------------------------------------- the API


def post(client, appointment_id: int, data: dict):
    return client.post(
        f"/api/appointments/{appointment_id}", data=data, headers=csrf_headers(client)
    )


@pytest.mark.parametrize("role", [Role.RECEPTIONIST, Role.ADMINISTRATOR], ids=str)
def test_receptionists_and_administrators_update_an_appointment(
    client, db_session, appointment, role
):
    log_in(client, account(db_session, f"synthetic.{role.value}", role).login)

    response = post(client, appointment.id, change(appointment, start_time="11:30"))

    assert response.status_code == 200
    body = response.json()
    assert (body["id"], body["start_time"], body["end_time"]) == (appointment.id, "11:30", "12:00")
    assert (body["patient_name"], body["status"]) == ("Synthetic Patient", "scheduled")
    assert stored(db_session, appointment.id)[3] == time(11, 30)


def test_an_invalid_change_returns_422_with_every_message(client, db_session, appointment):
    log_in(client, account(db_session, "synthetic.receptionist", Role.RECEPTIONIST).login)

    response = post(client, appointment.id, change(appointment, start_time="12:00", reason=""))

    assert response.status_code == 422
    assert response.json() == {
        "detail": "Invalid appointment data.",
        "errors": {
            "start_time": MESSAGES["outside_availability"],
            "reason": MESSAGES["reason_missing"],
        },
    }
    assert stored(db_session, appointment.id)[3:] == (time(9), "Synthetic follow-up")


@pytest.mark.parametrize("status", [AppointmentStatus.COMPLETED, AppointmentStatus.CANCELLED])
def test_completed_and_cancelled_appointments_are_refused_with_409(
    client, db_session, doctor, patient, status
):
    done = book(db_session, doctor, patient, status=status)
    log_in(client, account(db_session, "synthetic.receptionist", Role.RECEPTIONIST).login)

    response = post(client, done.id, change(done, reason="Synthetic corrected reason"))

    assert (response.status_code, response.json()) == (409, {"detail": NOT_UPDATABLE[status]})


def test_an_unknown_appointment_is_not_found(client, db_session, appointment):
    log_in(client, account(db_session, "synthetic.receptionist", Role.RECEPTIONIST).login)

    assert post(client, appointment.id + 1000, change(appointment)).status_code == 404


def test_a_doctor_cannot_update_even_their_own_appointment(client, db_session, appointment):
    log_in(client, "synthetic.doctor")

    response = post(client, appointment.id, change(appointment, start_time="11:00"))

    assert (response.status_code, response.json()) == (403, {"detail": NOT_PERMITTED})
    assert stored(db_session, appointment.id)[3] == time(9)


def test_updating_needs_a_session(client, db_session, appointment):
    response = post(client, appointment.id, change(appointment, start_time="11:00"))

    assert (response.status_code, response.json()) == (401, {"detail": NOT_AUTHENTICATED})
    assert db_session.scalar(select(Appointment.start_time)) == time(9)
