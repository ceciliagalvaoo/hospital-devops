"""Integration tests for recording a consultation (T-07.2): the rules, the ownership and the
atomic completion of the appointment. Synthetic data only. The validation, ownership and
atomicity tests of US-07 are T-07.4 (#112).
"""

from datetime import date, time, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError

from app.access import NOT_AUTHENTICATED, NOT_PERMITTED
from app.appointments import hospital_now
from app.consultations import (
    MESSAGES,
    NOT_SCHEDULED,
    InvalidConsultation,
    record_consultation,
    validate_consultation,
)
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
from app.routes.appointments import INVALID_CONSULTATION, NOT_YOUR_APPOINTMENT
from tests.csrf import csrf_headers

PASSWORD = "synthetic-password"
DAY = date(2027, 3, 1)


# ---------------------------------------------------------------- the rules (no database)


def test_a_valid_consultation_is_cleaned():
    details = validate_consultation(
        DAY, " 2027-03-02 ", "  Synthetic diagnosis ", "\nNotes.\n", DAY + timedelta(days=5)
    )

    assert (details.visit_date, details.diagnosis, details.notes) == (
        date(2027, 3, 2),
        "Synthetic diagnosis",
        "Notes.",
    )


@pytest.mark.parametrize("visit", [DAY, DAY + timedelta(days=5)], ids=["appointment-day", "today"])
def test_the_visit_date_may_be_the_appointment_day_or_today(visit):
    details = validate_consultation(DAY, visit.isoformat(), "D", "N", DAY + timedelta(days=5))

    assert details.visit_date == visit


@pytest.mark.parametrize(
    ("visit", "message"),
    [
        ("", MESSAGES["visit_date_missing"]),
        ("01/03/2027", MESSAGES["visit_date_invalid"]),
        ("2027-02-28", "The visit date cannot be before the appointment's date, 2027-03-01."),
        ("2027-03-07", MESSAGES["visit_date_future"]),
    ],
    ids=["missing", "malformed", "before-appointment", "future"],
)
def test_invalid_visit_dates_are_refused(visit, message):
    with pytest.raises(InvalidConsultation) as refused:
        validate_consultation(DAY, visit, "D", "N", DAY + timedelta(days=5))

    assert refused.value.errors == {"visit_date": message}


def test_an_upcoming_appointment_cannot_be_recorded_yet():
    with pytest.raises(InvalidConsultation) as refused:
        validate_consultation(DAY, "2027-03-01", "D", "N", DAY - timedelta(days=1))

    assert refused.value.errors == {
        "visit_date": "This appointment is on 2027-03-01. Record the consultation from that day."
    }


def test_every_invalid_field_is_reported_at_once():
    with pytest.raises(InvalidConsultation) as refused:
        validate_consultation(DAY, "", "  ", "x" * 4001, DAY)

    assert refused.value.errors == {
        "visit_date": "Enter the visit date.",
        "diagnosis": "Enter the diagnosis.",
        "notes": "The notes can have at most 4000 characters.",
    }


@pytest.mark.parametrize(("field", "limit"), [("diagnosis", 200), ("notes", 4000)])
def test_the_clinical_fields_have_a_maximum_length(field, limit):
    values = {"diagnosis": "D", "notes": "N"}
    validate_consultation(DAY, "2027-03-01", **(values | {field: "x" * limit}), today=DAY)

    with pytest.raises(InvalidConsultation) as refused:
        validate_consultation(DAY, "2027-03-01", **(values | {field: "x" * (limit + 1)}), today=DAY)

    assert refused.value.errors == {field: MESSAGES[f"{field}_too_long"]}


# ---------------------------------------------------------------- through the API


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


def make_doctor(db_session, login: str) -> Doctor:
    doctor = Doctor(
        account=account(db_session, login, Role.DOCTOR),
        full_name=f"Dr {login}",
        specialisation=Specialisation.CARDIOLOGY,
    )
    db_session.add(doctor)
    db_session.commit()
    return doctor


@pytest.fixture
def today() -> date:
    return hospital_now().date()


@pytest.fixture
def appointment(db_session, today) -> Appointment:
    booked = Appointment(
        doctor=make_doctor(db_session, "synthetic.doctor"),
        patient=Patient(full_name="Ana Synthetic", date_of_birth=date(1990, 5, 17)),
        appointment_date=today - timedelta(days=1),
        start_time=time(9),
        reason="Synthetic reason",
    )
    db_session.add(booked)
    db_session.commit()
    return booked


def submit(client, appointment_id: int, **fields):
    data = {"visit_date": "", "diagnosis": "Synthetic diagnosis", "notes": "Synthetic notes."}
    return client.post(
        f"/api/appointments/{appointment_id}/consultation",
        data=data | fields,
        headers=csrf_headers(client),
    )


def records(db_session) -> int:
    return db_session.scalar(select(func.count()).select_from(MedicalRecord))


def status_of(db_session, appointment) -> str:
    return db_session.scalar(
        text("SELECT status FROM appointments WHERE id = :id"), {"id": appointment.id}
    )


def test_the_doctor_records_the_consultation_and_completes_the_appointment(
    client, db_session, appointment, today
):
    log_in(client, "synthetic.doctor")

    response = submit(client, appointment.id, visit_date=today.isoformat())

    assert response.status_code == 201
    assert response.json() == {
        "appointment_id": appointment.id,
        "status": "completed",
        "visit_date": today.isoformat(),
        "diagnosis": "Synthetic diagnosis",
        "notes": "Synthetic notes.",
    }
    saved = db_session.scalars(select(MedicalRecord)).one()
    assert (saved.appointment_id, saved.patient_id, saved.doctor_id) == (
        appointment.id,
        appointment.patient_id,
        appointment.doctor_id,
    )
    assert status_of(db_session, appointment) == "completed"


def test_invalid_data_saves_nothing_and_keeps_the_appointment_scheduled(
    client, db_session, appointment, today
):
    log_in(client, "synthetic.doctor")

    response = submit(
        client, appointment.id, visit_date=(today + timedelta(days=1)).isoformat(), notes=" "
    )

    assert response.status_code == 422
    assert response.json() == {
        "detail": INVALID_CONSULTATION,
        "errors": {
            "visit_date": MESSAGES["visit_date_future"],
            "notes": MESSAGES["notes_missing"],
        },
    }
    assert records(db_session) == 0
    assert status_of(db_session, appointment) == "scheduled"


@pytest.mark.parametrize("state", [AppointmentStatus.COMPLETED, AppointmentStatus.CANCELLED])
def test_only_a_scheduled_appointment_can_be_recorded(
    client, db_session, appointment, today, state
):
    appointment.status = state
    db_session.commit()
    log_in(client, "synthetic.doctor")

    response = submit(client, appointment.id, visit_date=today.isoformat())

    assert (response.status_code, response.json()) == (409, {"detail": NOT_SCHEDULED[state]})
    assert records(db_session) == 0


def test_a_second_submission_is_refused(client, db_session, appointment, today):
    log_in(client, "synthetic.doctor")
    assert submit(client, appointment.id, visit_date=today.isoformat()).status_code == 201

    response = submit(client, appointment.id, visit_date=today.isoformat(), diagnosis="Other")

    assert response.status_code == 409
    assert records(db_session) == 1
    assert db_session.scalars(select(MedicalRecord.diagnosis)).one() == "Synthetic diagnosis"


def test_a_failed_save_leaves_the_appointment_scheduled(client, db_session, appointment, today):
    # A record saved in the meantime (bypassing the status): the unique appointment of the
    # records table refuses the second one, and the status change is rolled back with it.
    db_session.execute(
        text(
            "INSERT INTO medical_records (appointment_id, patient_id, doctor_id, visit_date, "
            "diagnosis, notes) VALUES (:a, :p, :d, :v, 'Earlier', 'Earlier notes')"
        ),
        {"a": appointment.id, "p": appointment.patient_id, "d": appointment.doctor_id, "v": today},
    )
    db_session.commit()
    log_in(client, "synthetic.doctor")

    response = submit(client, appointment.id, visit_date=today.isoformat())

    assert (response.status_code, response.json()) == (
        409,
        {"detail": NOT_SCHEDULED[AppointmentStatus.COMPLETED]},
    )
    assert status_of(db_session, appointment) == "scheduled"
    assert records(db_session) == 1


def test_another_doctor_cannot_record_the_consultation(client, db_session, appointment, today):
    make_doctor(db_session, "synthetic.doctor.other")
    log_in(client, "synthetic.doctor.other")

    response = submit(client, appointment.id, visit_date=today.isoformat())

    assert (response.status_code, response.json()) == (403, {"detail": NOT_YOUR_APPOINTMENT})
    assert records(db_session) == 0
    assert status_of(db_session, appointment) == "scheduled"


def test_a_doctor_account_without_a_profile_cannot_record(client, db_session, appointment, today):
    account(db_session, "synthetic.doctor.unlinked", Role.DOCTOR)
    log_in(client, "synthetic.doctor.unlinked")

    assert submit(client, appointment.id, visit_date=today.isoformat()).status_code == 403


@pytest.mark.parametrize("role", [Role.RECEPTIONIST, Role.ADMINISTRATOR], ids=str)
def test_staff_cannot_record_clinical_information(client, db_session, appointment, today, role):
    account(db_session, f"synthetic.{role.value}", role)
    log_in(client, f"synthetic.{role.value}")

    response = submit(client, appointment.id, visit_date=today.isoformat())

    assert (response.status_code, response.json()) == (403, {"detail": NOT_PERMITTED})
    assert records(db_session) == 0


def test_an_unknown_appointment_is_not_found(client, db_session, appointment, today):
    log_in(client, "synthetic.doctor")

    assert submit(client, 999999, visit_date=today.isoformat()).status_code == 404


def test_recording_needs_a_session(client, appointment, today):
    response = submit(client, appointment.id, visit_date=today.isoformat())

    assert (response.status_code, response.json()) == (401, {"detail": NOT_AUTHENTICATED})


def test_other_database_errors_are_not_reported_as_a_completed_appointment(appointment):
    # Only the unique appointment of the records table means "already recorded".
    class FailingSession:
        def add(self, item):
            pass

        def commit(self):
            raise IntegrityError("INSERT", {}, Exception("another constraint"))

        def rollback(self):
            self.rolled_back = True

    session = FailingSession()
    details = validate_consultation(DAY, "2027-03-01", "D", "N", DAY)

    with pytest.raises(IntegrityError):
        record_consultation(session, appointment, details)
    assert session.rolled_back
