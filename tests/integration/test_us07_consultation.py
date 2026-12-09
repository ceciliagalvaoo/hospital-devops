"""Acceptance, validation, ownership and atomicity tests of US-07, record a consultation
(T-07.4, #112).

Every case records the consultation through both channels: the JSON API
(`POST /api/appointments/<id>/consultation`) and the consultation form
(`POST /appointments/<id>/consultation`). Synthetic data only.
"""

import re
import threading
from datetime import date, time, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select, text
from sqlalchemy.orm import Session

from app import consultations
from app.access import NOT_PERMITTED
from app.appointments import hospital_now
from app.consultations import MESSAGES, NOT_SCHEDULED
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
from app.routes.appointments import NOT_YOUR_APPOINTMENT
from tests.csrf import csrf_headers

PASSWORD = "synthetic-password"
HTML = {"Accept": "text/html"}
JSON = {"Accept": "application/json"}
CHANNELS = ["api", "page"]


@pytest.fixture
def client(db_session):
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
    doctor = Doctor(
        account=account(session, login, Role.DOCTOR),
        full_name=f"Dr {login}",
        specialisation=Specialisation.CARDIOLOGY,
    )
    session.add(doctor)
    session.commit()
    return doctor


def book(session, doctor_id, patient, day, status=AppointmentStatus.SCHEDULED) -> Appointment:
    appointment = Appointment(
        doctor_id=doctor_id,
        patient=patient,
        appointment_date=day,
        start_time=time(9),
        reason="Synthetic reason",
        status=status,
    )
    session.add(appointment)
    session.commit()
    return appointment


def record(client, channel: str, appointment_id: int, **fields):
    data = {
        "visit_date": hospital_now().date().isoformat(),
        "diagnosis": "Synthetic diagnosis",
        "notes": "Synthetic notes.",
    } | fields
    if channel == "api":
        return client.post(
            f"/api/appointments/{appointment_id}/consultation",
            data=data,
            headers=csrf_headers(client) | JSON,
        )
    token = csrf_headers(client)["X-CSRF-Token"]
    return client.post(
        f"/appointments/{appointment_id}/consultation",
        data=data | {"csrf_token": token},
        headers=HTML,
        follow_redirects=False,
    )


def assert_recorded(response, channel: str, appointment_id: int) -> None:
    if channel == "api":
        assert response.status_code == 201
        assert response.json()["status"] == "completed"
    else:
        assert response.status_code == 303
        assert response.headers["location"] == f"/appointments?completed={appointment_id}"


def errors_of(response, channel: str) -> dict[str, str]:
    assert response.status_code == 422
    if channel == "api":
        return response.json()["errors"]
    fields = re.findall(r'<p class="field-error" id="([a-z_]+)-error">([^<]+)</p>', response.text)
    return {field: message.replace("&#39;", "'") for field, message in fields}


def saved(db_session) -> list[MedicalRecord]:
    return list(db_session.scalars(select(MedicalRecord)))


def status_of(db_session, appointment) -> str:
    return db_session.scalar(
        text("SELECT status FROM appointments WHERE id = :id"), {"id": appointment.id}
    )


@pytest.fixture
def today() -> date:
    return hospital_now().date()


@pytest.fixture
def doctor(db_session) -> Doctor:
    return make_doctor(db_session, "synthetic.doctor")


@pytest.fixture
def patient(db_session) -> Patient:
    patient = Patient(full_name="Ana Synthetic", date_of_birth=date(1990, 5, 17))
    db_session.add(patient)
    db_session.commit()
    return patient


@pytest.fixture
def appointment(db_session, doctor, patient, today) -> Appointment:
    return book(db_session, doctor.id, patient, today - timedelta(days=1))


# ---------------------------------------------------------------- criterion 1: the assigned doctor


@pytest.mark.parametrize("channel", CHANNELS)
def test_the_assigned_doctor_saves_the_record_and_completes_the_appointment(
    client, db_session, appointment, today, channel
):
    log_in(client, "synthetic.doctor")

    response = record(
        client, channel, appointment.id, diagnosis=" Synthetic diagnosis ", notes="Line 1\nLine 2"
    )

    assert_recorded(response, channel, appointment.id)
    [record_] = saved(db_session)
    assert (record_.appointment_id, record_.patient_id, record_.doctor_id) == (
        appointment.id,
        appointment.patient_id,
        appointment.doctor_id,
    )
    assert (record_.visit_date, record_.diagnosis, record_.notes) == (
        today,
        "Synthetic diagnosis",
        "Line 1\nLine 2",
    )
    assert status_of(db_session, appointment) == "completed"


@pytest.mark.parametrize("channel", CHANNELS)
def test_the_visit_date_may_be_the_appointments_date(client, db_session, appointment, channel):
    log_in(client, "synthetic.doctor")

    day = appointment.appointment_date.isoformat()
    assert_recorded(
        record(client, channel, appointment.id, visit_date=day), channel, appointment.id
    )
    assert saved(db_session)[0].visit_date == appointment.appointment_date


# ---------------------------------------------------------------- required fields and limits


@pytest.mark.parametrize("channel", CHANNELS)
def test_every_required_field_is_reported_and_nothing_is_saved(
    client, db_session, appointment, channel
):
    log_in(client, "synthetic.doctor")

    response = record(client, channel, appointment.id, visit_date="", diagnosis=" ", notes="\n")

    assert errors_of(response, channel) == {
        "visit_date": MESSAGES["visit_date_missing"],
        "diagnosis": MESSAGES["diagnosis_missing"],
        "notes": MESSAGES["notes_missing"],
    }
    assert saved(db_session) == []
    assert status_of(db_session, appointment) == "scheduled"


@pytest.mark.parametrize("channel", CHANNELS)
@pytest.mark.parametrize(
    ("visit", "message"),
    [
        ("yesterday-1", "The visit date cannot be before the appointment's date, {day}."),
        ("tomorrow", MESSAGES["visit_date_future"]),
        ("08/12/2026", MESSAGES["visit_date_invalid"]),
    ],
    ids=["before-appointment", "future", "malformed"],
)
def test_visit_dates_outside_the_appointment_and_today_are_refused(
    client, db_session, appointment, today, channel, visit, message
):
    value = {
        "yesterday-1": (appointment.appointment_date - timedelta(days=1)).isoformat(),
        "tomorrow": (today + timedelta(days=1)).isoformat(),
    }.get(visit, visit)
    log_in(client, "synthetic.doctor")

    response = record(client, channel, appointment.id, visit_date=value)

    assert errors_of(response, channel) == {
        "visit_date": message.format(day=appointment.appointment_date)
    }
    assert saved(db_session) == []


@pytest.mark.parametrize("channel", CHANNELS)
def test_an_upcoming_appointment_cannot_be_recorded_before_its_date(
    client, db_session, doctor, patient, today, channel
):
    upcoming = book(db_session, doctor.id, patient, today + timedelta(days=2))
    log_in(client, "synthetic.doctor")

    response = record(client, channel, upcoming.id)

    assert errors_of(response, channel) == {
        "visit_date": MESSAGES["appointment_upcoming"].format(day=upcoming.appointment_date)
    }
    assert status_of(db_session, upcoming) == "scheduled"


@pytest.mark.parametrize("channel", CHANNELS)
@pytest.mark.parametrize(("field", "limit"), [("diagnosis", 200), ("notes", 4000)])
def test_the_clinical_fields_are_limited(client, db_session, appointment, channel, field, limit):
    log_in(client, "synthetic.doctor")

    refused = record(client, channel, appointment.id, **{field: "x" * (limit + 1)})
    accepted = record(client, channel, appointment.id, **{field: "x" * limit})

    assert errors_of(refused, channel) == {field: MESSAGES[f"{field}_too_long"]}
    assert_recorded(accepted, channel, appointment.id)
    assert len(getattr(saved(db_session)[0], field)) == limit


# ---------------------------------------------------------------- criterion 2: ownership


@pytest.mark.parametrize("channel", CHANNELS)
def test_another_doctor_is_refused_and_nothing_changes(client, db_session, appointment, channel):
    make_doctor(db_session, "synthetic.doctor.other")
    log_in(client, "synthetic.doctor.other")

    response = record(client, channel, appointment.id)

    assert response.status_code == 403
    if channel == "api":
        assert response.json() == {"detail": NOT_YOUR_APPOINTMENT}
    else:
        assert "You can record consultations only for your own appointments." in response.text
    assert saved(db_session) == []
    assert status_of(db_session, appointment) == "scheduled"


@pytest.mark.parametrize("channel", CHANNELS)
def test_a_doctor_account_without_a_profile_is_refused(client, db_session, appointment, channel):
    account(db_session, "synthetic.doctor.unlinked", Role.DOCTOR)
    log_in(client, "synthetic.doctor.unlinked")

    assert record(client, channel, appointment.id).status_code == 403
    assert saved(db_session) == []


@pytest.mark.parametrize("channel", CHANNELS)
@pytest.mark.parametrize("role", [Role.RECEPTIONIST, Role.ADMINISTRATOR], ids=str)
def test_receptionists_and_administrators_cannot_record_clinical_information(
    client, db_session, appointment, channel, role
):
    account(db_session, f"synthetic.{role.value}", role)
    log_in(client, f"synthetic.{role.value}")

    response = record(client, channel, appointment.id)

    # Refused for the role, before any ownership check (RBAC matrix).
    assert response.status_code == 403
    if channel == "api":
        assert response.json() == {"detail": NOT_PERMITTED}
    else:
        assert "Your role does not have access to this page." in response.text
    assert saved(db_session) == []
    assert status_of(db_session, appointment) == "scheduled"


@pytest.mark.parametrize("channel", CHANNELS)
def test_recording_needs_a_session(client, db_session, appointment, channel):
    assert record(client, channel, appointment.id).status_code == 401
    assert saved(db_session) == []


# ---------------------------------------------------------------- duplicate completion, cancelled


@pytest.mark.parametrize("channel", CHANNELS)
def test_a_second_completion_is_refused_and_the_first_record_is_kept(
    client, db_session, appointment, channel
):
    log_in(client, "synthetic.doctor")
    assert_recorded(record(client, channel, appointment.id), channel, appointment.id)

    response = record(client, channel, appointment.id, diagnosis="Another diagnosis")

    assert response.status_code == 409
    if channel == "api":
        assert response.json() == {"detail": NOT_SCHEDULED[AppointmentStatus.COMPLETED]}
    else:
        assert "<h1>Consultation already recorded</h1>" in response.text
    assert [r.diagnosis for r in saved(db_session)] == ["Synthetic diagnosis"]


@pytest.mark.parametrize("channel", CHANNELS)
def test_a_cancelled_appointment_cannot_be_recorded(
    client, db_session, doctor, patient, today, channel
):
    cancelled = book(db_session, doctor.id, patient, today, AppointmentStatus.CANCELLED)
    log_in(client, "synthetic.doctor")

    response = record(client, channel, cancelled.id)

    assert response.status_code == 409
    if channel == "api":
        assert response.json() == {"detail": NOT_SCHEDULED[AppointmentStatus.CANCELLED]}
    else:
        assert "<h1>Appointment cancelled</h1>" in response.text
    assert saved(db_session) == []
    assert status_of(db_session, cancelled) == "cancelled"


# ---------------------------------------------------------------- atomic persistence


@pytest.mark.parametrize("channel", CHANNELS)
def test_a_failed_save_keeps_neither_the_record_nor_the_new_status(
    client, db_session, appointment, today, channel
):
    # A record already exists for the scheduled appointment (written around the rules): the
    # insert fails, and the status change of the same transaction is rolled back with it.
    db_session.execute(
        text(
            "INSERT INTO medical_records (appointment_id, patient_id, doctor_id, visit_date, "
            "diagnosis, notes) VALUES (:a, :p, :d, :v, 'Earlier', 'Earlier notes')"
        ),
        {"a": appointment.id, "p": appointment.patient_id, "d": appointment.doctor_id, "v": today},
    )
    db_session.commit()
    log_in(client, "synthetic.doctor")

    response = record(client, channel, appointment.id)

    assert response.status_code == 409
    assert status_of(db_session, appointment) == "scheduled"
    assert [r.diagnosis for r in saved(db_session)] == ["Earlier"]


@pytest.fixture
def committed(db_engine):
    """A doctor, a patient and a past scheduled appointment committed to the test database,
    for concurrent requests that each use their own session; deleted afterwards."""
    with Session(db_engine) as session:
        doctor = make_doctor(session, "synthetic.concurrent.doctor")
        patient = Patient(full_name="Synthetic Concurrent Patient", date_of_birth=date(1990, 5, 17))
        session.add(patient)
        session.commit()
        appointment = book(session, doctor.id, patient, hospital_now().date() - timedelta(days=1))
        ids = {"doctor": doctor.id, "patient": patient.id, "appointment": appointment.id}
    yield ids
    with Session(db_engine) as session:
        session.execute(delete(MedicalRecord).where(MedicalRecord.doctor_id == ids["doctor"]))
        session.execute(delete(Appointment).where(Appointment.doctor_id == ids["doctor"]))
        session.execute(delete(Doctor).where(Doctor.id == ids["doctor"]))
        session.execute(delete(Patient).where(Patient.id == ids["patient"]))
        session.execute(
            delete(StaffAccount).where(StaffAccount.login == "synthetic.concurrent.doctor")
        )
        session.commit()


def test_two_simultaneous_completions_save_one_record(
    db_engine, app_uses_test_database, committed, monkeypatch
):
    # Both requests are released together into the check of the appointment: one locks it and
    # completes it, the other waits for the lock, finds it completed and is refused.
    both_ready = threading.Barrier(2, timeout=10)
    check = consultations.recordable_appointment

    def wait_then_check(db, account, appointment_id):
        both_ready.wait()
        return check(db, account, appointment_id)

    monkeypatch.setattr("app.routes.appointments.recordable_appointment", wait_then_check)
    responses = []

    def submit(diagnosis: str) -> None:
        with TestClient(app) as browser:
            log_in(browser, "synthetic.concurrent.doctor")
            responses.append(record(browser, "api", committed["appointment"], diagnosis=diagnosis))

    threads = [threading.Thread(target=submit, args=(f"Diagnosis {n}",)) for n in (1, 2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=30)

    assert sorted(response.status_code for response in responses) == [201, 409]
    with Session(db_engine) as session:
        count = session.scalar(
            select(func.count())
            .select_from(MedicalRecord)
            .where(MedicalRecord.appointment_id == committed["appointment"])
        )
        status = session.get(Appointment, committed["appointment"]).status
    assert (count, status) == (1, AppointmentStatus.COMPLETED)
