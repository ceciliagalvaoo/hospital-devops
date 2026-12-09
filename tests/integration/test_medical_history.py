"""Tests of the medical history retrieval of US-08 (T-08.1, #116): app/medical_history.py and
`GET /api/patients/<id>/medical-history`. Synthetic data only."""

from datetime import UTC, date, datetime, time, timedelta

import pytest
from fastapi.testclient import TestClient

from app.appointments import NotYourPatient
from app.db import get_session
from app.main import app
from app.medical_history import medical_history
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
DAY = date(2026, 11, 2)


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


def appointment(db_session, doctor, patient, day, status, start=time(9)) -> Appointment:
    booked = Appointment(
        doctor_id=doctor.id,
        patient=patient,
        appointment_date=day,
        start_time=start,
        reason="Synthetic reason",
        status=status,
    )
    db_session.add(booked)
    db_session.commit()
    return booked


def consultation(db_session, doctor, patient, day, diagnosis, saved_at=None, start=time(9)):
    """A completed appointment and its medical record, saved at `saved_at` when given."""
    done = appointment(db_session, doctor, patient, day, AppointmentStatus.COMPLETED, start)
    record = MedicalRecord(
        appointment_id=done.id,
        patient_id=patient.id,
        doctor_id=doctor.id,
        visit_date=day,
        diagnosis=diagnosis,
        notes=f"Notes of {diagnosis}.",
    )
    if saved_at is not None:
        record.created_at = saved_at
    db_session.add(record)
    db_session.commit()
    return record


@pytest.fixture
def doctor(db_session) -> Doctor:
    return make_doctor(db_session, "synthetic.doctor")


@pytest.fixture
def colleague(db_session) -> Doctor:
    return make_doctor(db_session, "synthetic.colleague", Specialisation.DERMATOLOGY)


@pytest.fixture
def patient(db_session) -> Patient:
    patient = Patient(full_name="Ana Synthetic", date_of_birth=date(1990, 5, 17))
    db_session.add(patient)
    db_session.commit()
    return patient


@pytest.fixture
def authorised(db_session, doctor, patient) -> Appointment:
    """The doctor's scheduled appointment with the patient: it authorises the history."""
    return appointment(
        db_session, doctor, patient, DAY + timedelta(days=60), AppointmentStatus.SCHEDULED
    )


def history(client, patient_id: int):
    return client.get(f"/api/patients/{patient_id}/medical-history")


# ---------------------------------------------------------------- retrieval


def test_the_history_lists_every_record_of_the_patient_oldest_first(
    client, db_session, doctor, colleague, patient, authorised
):
    later = consultation(db_session, doctor, patient, DAY + timedelta(days=7), "Second visit")
    earlier = consultation(db_session, colleague, patient, DAY, "First visit")
    log_in(client, "synthetic.doctor")

    response = history(client, patient.id)

    assert response.status_code == 200
    body = response.json()
    assert body["patient"]["record_number"] == patient.record_number
    assert body["patient"]["full_name"] == "Ana Synthetic"
    assert [r["id"] for r in body["records"]] == [earlier.id, later.id]
    assert body["records"][0] == {
        "id": earlier.id,
        "appointment_id": earlier.appointment_id,
        "visit_date": DAY.isoformat(),
        "doctor": {
            "id": colleague.id,
            "full_name": "Dr synthetic.colleague",
            "specialisation": "dermatology",
        },
        "diagnosis": "First visit",
        "notes": "Notes of First visit.",
        "recorded_at": earlier.created_at.isoformat(),
    }


def test_records_of_the_same_visit_date_follow_the_order_they_were_saved(
    db_session, doctor, colleague, patient, authorised
):
    saved = datetime(2026, 11, 2, 12, tzinfo=UTC)
    second = consultation(db_session, doctor, patient, DAY, "Second", saved, time(11))
    first = consultation(db_session, colleague, patient, DAY, "First", saved - timedelta(hours=2))
    third = consultation(db_session, colleague, patient, DAY, "Third", saved, time(14))

    result = medical_history(db_session, doctor.account, patient.id)

    assert [r.id for r in result.records] == [first.id, second.id, third.id]


def test_other_patients_records_are_not_included(client, db_session, doctor, patient, authorised):
    other = Patient(full_name="Bruno Synthetic", date_of_birth=date(1985, 1, 9))
    db_session.add(other)
    db_session.commit()
    consultation(db_session, doctor, other, DAY, "Other patient")
    own = consultation(db_session, doctor, patient, DAY, "Own patient", start=time(10))
    log_in(client, "synthetic.doctor")

    assert [r["id"] for r in history(client, patient.id).json()["records"]] == [own.id]


def test_a_patient_without_records_has_an_empty_history(client, patient, authorised):
    log_in(client, "synthetic.doctor")

    response = history(client, patient.id)

    assert response.status_code == 200
    assert response.json()["records"] == []


def test_a_completed_appointment_also_authorises_the_history(
    client, db_session, colleague, patient
):
    record = consultation(db_session, colleague, patient, DAY, "Seen once")
    log_in(client, "synthetic.colleague")

    assert [r["id"] for r in history(client, patient.id).json()["records"]] == [record.id]


# ---------------------------------------------------------------- access


def test_a_doctor_with_only_a_cancelled_appointment_is_refused(client, db_session, doctor, patient):
    appointment(db_session, doctor, patient, DAY, AppointmentStatus.CANCELLED)
    log_in(client, "synthetic.doctor")

    response = history(client, patient.id)

    assert response.status_code == 403
    assert response.json() == {"detail": NOT_YOUR_PATIENT}


def test_an_unrelated_doctor_is_refused(client, db_session, colleague, patient, authorised):
    consultation(db_session, colleague, patient, DAY, "Written by the colleague")
    make_doctor(db_session, "synthetic.unrelated")
    log_in(client, "synthetic.unrelated")

    response = history(client, patient.id)

    assert response.status_code == 403
    assert response.json() == {"detail": NOT_YOUR_PATIENT}


def test_an_unknown_patient_is_refused_like_an_unrelated_one(client, doctor, patient, authorised):
    log_in(client, "synthetic.doctor")

    response = history(client, patient.id + 1000)

    assert response.status_code == 403
    assert response.json() == {"detail": NOT_YOUR_PATIENT}


def test_a_doctor_account_without_a_profile_is_refused(client, db_session, patient, authorised):
    account(db_session, "synthetic.unlinked", Role.DOCTOR)
    log_in(client, "synthetic.unlinked")

    assert history(client, patient.id).status_code == 403


@pytest.mark.parametrize("role", [Role.RECEPTIONIST, Role.ADMINISTRATOR], ids=str)
def test_receptionists_and_administrators_cannot_read_medical_histories(
    client, db_session, patient, authorised, role
):
    account(db_session, f"synthetic.{role.value}", role)
    log_in(client, f"synthetic.{role.value}")

    response = history(client, patient.id)

    assert response.status_code == 403
    assert "records" not in response.json()


def test_the_history_needs_a_session(client, patient, authorised):
    assert history(client, patient.id).status_code == 401


@pytest.mark.parametrize("role", [Role.RECEPTIONIST, Role.ADMINISTRATOR], ids=str)
def test_the_history_module_refuses_other_roles_too(db_session, patient, authorised, role):
    staff = account(db_session, f"synthetic.module.{role.value}", role)

    with pytest.raises(NotYourPatient):
        medical_history(db_session, staff, patient.id)


def test_the_history_module_refuses_an_unrelated_doctor(db_session, colleague, patient):
    with pytest.raises(NotYourPatient):
        medical_history(db_session, colleague.account, patient.id)
