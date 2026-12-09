"""Acceptance, ordering and access tests of US-08, read previous medical records (T-08.3, #118).

Every case reads the history through both channels: the JSON API
(`GET /api/patients/<id>/medical-history`) and the history page
(`/records/patients/<id>/history`). Synthetic data only.
"""

import re
from datetime import UTC, date, datetime, time, timedelta
from html import unescape

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import update

from app.appointments import hospital_now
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
from app.routes.patients import NOT_YOUR_PATIENT
from tests.csrf import csrf_headers

PASSWORD = "synthetic-password"
CHANNELS = ["api", "page"]
EMPTY = "No medical records yet."
CLINICAL_TEXT = "Synthetic confidential diagnosis"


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


def make_doctor(db_session, login: str, specialisation=Specialisation.CARDIOLOGY) -> Doctor:
    doctor = Doctor(
        account=account(db_session, login, Role.DOCTOR),
        full_name=f"Dr {login}",
        specialisation=specialisation,
    )
    db_session.add(doctor)
    db_session.commit()
    return doctor


def book(db_session, doctor, patient, day, status, start=time(9)) -> Appointment:
    appointment = Appointment(
        doctor_id=doctor.id,
        patient=patient,
        appointment_date=day,
        start_time=start,
        reason="Synthetic reason",
        status=status,
    )
    db_session.add(appointment)
    db_session.commit()
    return appointment


def consultation(db_session, doctor, patient, day, diagnosis, saved_at, start=time(9)):
    done = book(db_session, doctor, patient, day, AppointmentStatus.COMPLETED, start)
    db_session.add(
        MedicalRecord(
            appointment_id=done.id,
            patient_id=patient.id,
            doctor_id=doctor.id,
            visit_date=day,
            diagnosis=diagnosis,
            notes=f"Notes of {diagnosis}.",
            created_at=saved_at,
        )
    )
    db_session.commit()


def read(client, channel: str, patient_id: int):
    if channel == "api":
        return client.get(f"/api/patients/{patient_id}/medical-history")
    return client.get(f"/records/patients/{patient_id}/history", headers={"Accept": "text/html"})


def diagnoses(response, channel: str) -> list[str]:
    assert response.status_code == 200
    if channel == "api":
        return [record["diagnosis"] for record in response.json()["records"]]
    return [
        unescape(found)
        for found in re.findall(r"<dt>Diagnosis</dt>\s*<dd>([^<]*)</dd>", response.text)
    ]


def assert_refused(response, channel: str, role_message: bool = False) -> None:
    assert response.status_code == 403
    assert CLINICAL_TEXT not in response.text
    if channel == "api":
        return
    if role_message:
        assert "Your role does not have access to this page." in response.text
    else:
        assert "You can open only the records of patients who have an appointment with you." in (
            response.text
        )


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
def authorised(db_session, doctor, patient) -> Appointment:
    """The doctor's upcoming scheduled appointment with the patient."""
    return book(db_session, doctor, patient, date(2027, 3, 1), AppointmentStatus.SCHEDULED)


@pytest.fixture
def history(db_session, patient):
    """Five records of the patient by two doctors, inserted out of order: two on the same day."""
    gp = make_doctor(db_session, "synthetic.gp", Specialisation.GENERAL_PRACTICE)
    derm = make_doctor(db_session, "synthetic.derm", Specialisation.DERMATOLOGY)
    noon = datetime(2026, 10, 5, 12, tzinfo=UTC)
    # "Fourth" is inserted before "Third" (lower id) but saved later the same visit date.
    consultation(db_session, derm, patient, date(2026, 10, 5), "Fourth", noon + timedelta(hours=3))
    consultation(db_session, gp, patient, date(2026, 10, 5), "Third", noon, time(11))
    consultation(db_session, derm, patient, date(2025, 2, 14), "First", noon, time(8))
    consultation(db_session, gp, patient, date(2026, 11, 30), CLINICAL_TEXT, noon, time(10))
    consultation(db_session, gp, patient, date(2026, 1, 20), "Second", noon, time(15))


# ---------------------------------------------------------------- criterion 1: chronological


@pytest.mark.parametrize("channel", CHANNELS)
def test_an_authorised_doctor_reads_every_record_in_chronological_order(
    client, history, patient, authorised, channel
):
    log_in(client, "synthetic.doctor")

    assert diagnoses(read(client, channel, patient.id), channel) == [
        "First",
        "Second",
        "Third",
        "Fourth",
        CLINICAL_TEXT,
    ]


@pytest.mark.parametrize("channel", CHANNELS)
def test_a_doctor_related_by_a_completed_appointment_reads_the_history(
    client, db_session, history, patient, channel
):
    # synthetic.gp wrote records, so their completed appointments relate them to the patient.
    log_in(client, "synthetic.gp")

    assert len(diagnoses(read(client, channel, patient.id), channel)) == 5


@pytest.mark.parametrize("channel", CHANNELS)
def test_a_consultation_recorded_through_the_application_appears_in_the_history(
    client, db_session, doctor, patient, channel
):
    yesterday = book(
        db_session,
        doctor,
        patient,
        hospital_now().date() - timedelta(days=1),
        AppointmentStatus.SCHEDULED,
    )
    log_in(client, "synthetic.doctor")
    data = {
        "visit_date": yesterday.appointment_date.isoformat(),
        "diagnosis": "Recorded through US-07",
        "notes": "Synthetic notes.",
    }
    recorded = client.post(
        f"/api/appointments/{yesterday.id}/consultation",
        data=data,
        headers=csrf_headers(client) | {"Accept": "application/json"},
    )
    assert recorded.status_code == 201

    assert diagnoses(read(client, channel, patient.id), channel) == ["Recorded through US-07"]


@pytest.mark.parametrize("channel", CHANNELS)
def test_only_the_patients_own_records_are_listed(
    client, db_session, doctor, patient, authorised, channel
):
    other = Patient(full_name="Bruno Synthetic", date_of_birth=date(1985, 1, 9))
    db_session.add(other)
    db_session.commit()
    consultation(db_session, doctor, other, date(2026, 3, 3), "Bruno's record", None)
    log_in(client, "synthetic.doctor")

    assert diagnoses(read(client, channel, patient.id), channel) == []


# ---------------------------------------------------------------- criterion 2: empty state


@pytest.mark.parametrize("channel", CHANNELS)
def test_an_authorised_patient_without_records_has_an_empty_history(
    client, patient, authorised, channel
):
    log_in(client, "synthetic.doctor")

    response = read(client, channel, patient.id)

    assert diagnoses(response, channel) == []
    if channel == "api":
        assert response.json()["patient"]["full_name"] == "Ana Synthetic"
    else:
        assert EMPTY in response.text


# ---------------------------------------------------------------- criterion 3: refused


@pytest.mark.parametrize("channel", CHANNELS)
@pytest.mark.parametrize("role", [Role.RECEPTIONIST, Role.ADMINISTRATOR], ids=str)
def test_receptionists_and_administrators_are_refused(
    client, db_session, history, patient, channel, role
):
    account(db_session, f"synthetic.{role.value}", role)
    log_in(client, f"synthetic.{role.value}")

    response = read(client, channel, patient.id)

    assert_refused(response, channel, role_message=True)
    if channel == "api":
        assert response.json() == {"detail": "Not permitted for this role."}


@pytest.mark.parametrize("channel", CHANNELS)
@pytest.mark.parametrize("case", ["unrelated", "cancelled-only", "no-profile", "unknown-patient"])
def test_doctors_without_a_relationship_are_refused(
    client, db_session, history, patient, channel, case
):
    login = "synthetic.other"
    if case == "no-profile":
        account(db_session, login, Role.DOCTOR)
    else:
        other = make_doctor(db_session, login)
        if case == "cancelled-only":
            book(db_session, other, patient, date(2027, 3, 1), AppointmentStatus.CANCELLED)
    target = patient.id + 1000 if case == "unknown-patient" else patient.id
    log_in(client, login)

    response = read(client, channel, target)

    assert_refused(response, channel)
    if channel == "api":
        assert response.json() == {"detail": NOT_YOUR_PATIENT}


@pytest.mark.parametrize("channel", CHANNELS)
def test_cancelling_the_only_appointment_ends_the_access(
    client, db_session, history, patient, authorised, channel
):
    log_in(client, "synthetic.doctor")
    assert read(client, channel, patient.id).status_code == 200

    db_session.execute(
        update(Appointment)
        .where(Appointment.id == authorised.id)
        .values(status=AppointmentStatus.CANCELLED)
    )
    db_session.commit()

    assert_refused(read(client, channel, patient.id), channel)


@pytest.mark.parametrize("channel", CHANNELS)
def test_the_history_needs_a_session(client, history, patient, channel):
    response = read(client, channel, patient.id)

    assert response.status_code == 401
    assert CLINICAL_TEXT not in response.text
