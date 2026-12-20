"""Integration tests for the doctor's CSV export of their consultations (T-18.1): the rows, the
scope and the role check; and for the records area page with the export action and the download
response (T-18.2). Synthetic data only. The acceptance and access tests of US-18 are
T-18.3.
"""

import csv
import io
import re
from datetime import date, datetime, time

import pytest
from fastapi.testclient import TestClient

from app.db import get_session
from app.export import COLUMNS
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
from app.routes import record_pages

pytestmark = pytest.mark.integration

PASSWORD = "synthetic-password"
EXPORT = "/records/export.csv"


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
    token = re.search(r'name="csrf_token" value="([^"]+)"', client.get("/login").text).group(1)
    data = {"login": login, "password": PASSWORD, "csrf_token": token}
    assert client.post("/login", data=data, follow_redirects=False).status_code == 303


def make_doctor(db_session, login: str, name: str) -> Doctor:
    doctor = Doctor(
        account=account(db_session, login, Role.DOCTOR),
        full_name=name,
        specialisation=Specialisation.CARDIOLOGY,
    )
    db_session.add(doctor)
    db_session.commit()
    return doctor


def make_patient(db_session, name: str, **fields) -> Patient:
    patient = Patient(full_name=name, date_of_birth=date(1990, 5, 17), **fields)
    db_session.add(patient)
    db_session.commit()
    return patient


def consultation(db_session, doctor, patient, day, start, diagnosis="Hypertension", **kw):
    appointment = Appointment(
        doctor=doctor,
        patient=patient,
        appointment_date=day,
        start_time=start,
        reason=kw.pop("reason", "Follow-up visit"),
        status=AppointmentStatus.COMPLETED,
    )
    db_session.add(appointment)
    db_session.flush()
    db_session.add(
        MedicalRecord(
            appointment_id=appointment.id,
            patient_id=patient.id,
            doctor_id=doctor.id,
            visit_date=kw.pop("visit_date", day),
            diagnosis=diagnosis,
            notes=kw.pop("notes", "Synthetic notes."),
        )
    )
    db_session.commit()


def text(response) -> str:
    """The file as text, without the byte order mark."""
    return response.content.decode("utf-8-sig")


def rows(response) -> list[dict[str, str]]:
    return list(csv.DictReader(io.StringIO(text(response))))


@pytest.fixture
def doctor(db_session) -> Doctor:
    return make_doctor(db_session, "synthetic.doctor", "Dr Synthetic")


@pytest.fixture
def other_doctor(db_session) -> Doctor:
    return make_doctor(db_session, "synthetic.other", "Dr Other")


def test_the_export_lists_the_doctors_consultations_in_the_documented_columns(
    client, db_session, doctor
):
    ana = make_patient(db_session, "Synthetic Ana", phone="+351 912 345 678", email="a@b.example")
    bruno = make_patient(db_session, "Synthetic Bruno")
    consultation(db_session, doctor, bruno, date(2026, 12, 7), time(10, 30), "Asthma")
    consultation(
        db_session, doctor, ana, date(2026, 11, 30), time(9), notes='Line one.\nLine two, "quoted".'
    )
    log_in(client, "synthetic.doctor")

    response = client.get(EXPORT)

    assert response.status_code == 200
    assert response.headers["content-type"] == "text/csv; charset=utf-8"
    assert text(response).splitlines()[0] == ",".join(COLUMNS)
    assert rows(response) == [
        {
            "record_number": ana.record_number,
            "patient_name": "Synthetic Ana",
            "date_of_birth": "1990-05-17",
            "visit_date": "2026-11-30",
            "appointment_date": "2026-11-30",
            "appointment_time": "09:00",
            "reason": "Follow-up visit",
            "diagnosis": "Hypertension",
            "notes": 'Line one.\nLine two, "quoted".',
        },
        {
            "record_number": bruno.record_number,
            "patient_name": "Synthetic Bruno",
            "date_of_birth": "1990-05-17",
            "visit_date": "2026-12-07",
            "appointment_date": "2026-12-07",
            "appointment_time": "10:30",
            "reason": "Follow-up visit",
            "diagnosis": "Asthma",
            "notes": "Synthetic notes.",
        },
    ]
    assert "912 345 678" not in text(response) and "a@b.example" not in text(response)


def test_the_records_of_other_doctors_are_left_out_also_for_a_shared_patient(
    client, db_session, doctor, other_doctor
):
    shared = make_patient(db_session, "Synthetic Shared")
    theirs = make_patient(db_session, "Synthetic Theirs")
    consultation(db_session, doctor, shared, date(2026, 12, 1), time(9), "Mine")
    consultation(db_session, other_doctor, shared, date(2026, 12, 2), time(9), "Other doctor's")
    consultation(db_session, other_doctor, theirs, date(2026, 12, 3), time(9), "Not my patient")
    log_in(client, "synthetic.doctor")

    exported = rows(client.get(EXPORT))

    assert [row["diagnosis"] for row in exported] == ["Mine"]
    assert "Synthetic Theirs" not in text(client.get(EXPORT))


def test_appointments_without_a_record_are_not_exported(client, db_session, doctor):
    patient = make_patient(db_session, "Synthetic Scheduled")
    db_session.add(
        Appointment(
            doctor=doctor,
            patient=patient,
            appointment_date=date(2026, 12, 28),
            start_time=time(9),
            reason="Not seen yet",
        )
    )
    db_session.commit()
    log_in(client, "synthetic.doctor")

    response = client.get(EXPORT)

    assert text(response) == ",".join(COLUMNS) + "\r\n"


def test_a_deactivated_patients_consultations_are_still_exported(client, db_session, doctor):
    patient = make_patient(db_session, "Synthetic Inactive", is_active=False)
    consultation(db_session, doctor, patient, date(2026, 12, 1), time(9))
    log_in(client, "synthetic.doctor")

    assert [row["patient_name"] for row in rows(client.get(EXPORT))] == ["Synthetic Inactive"]


def test_formula_values_are_neutralised_in_the_file(client, db_session, doctor):
    patient = make_patient(db_session, "=Synthetic Formula")
    consultation(
        db_session,
        doctor,
        patient,
        date(2026, 12, 1),
        time(9),
        "+cmd|' /C calc'!A0",
        reason="@SUM(1+1)",
        notes='=HYPERLINK("http://example.invalid")',
    )
    log_in(client, "synthetic.doctor")

    (row,) = rows(client.get(EXPORT))

    assert row["patient_name"] == "'=Synthetic Formula"
    assert row["reason"] == "'@SUM(1+1)"
    assert row["diagnosis"] == "'+cmd|' /C calc'!A0"
    assert row["notes"] == '\'=HYPERLINK("http://example.invalid")'


def test_a_doctor_account_without_a_profile_exports_only_the_header(client, db_session):
    account(db_session, "synthetic.unlinked", Role.DOCTOR)
    log_in(client, "synthetic.unlinked")

    response = client.get(EXPORT)

    assert response.status_code == 200
    assert text(response) == ",".join(COLUMNS) + "\r\n"


@pytest.mark.parametrize("role", [Role.RECEPTIONIST, Role.ADMINISTRATOR], ids=str)
def test_receptionists_and_administrators_are_refused(client, db_session, doctor, role):
    patient = make_patient(db_session, "Synthetic Hidden")
    consultation(db_session, doctor, patient, date(2026, 12, 1), time(9))
    account(db_session, f"synthetic.{role.value}", role)
    log_in(client, f"synthetic.{role.value}")

    response = client.get(EXPORT, headers={"Accept": "application/json"})

    assert response.status_code == 403
    assert "Synthetic Hidden" not in response.text


def test_an_unauthenticated_request_is_refused(client, db_session, doctor):
    patient = make_patient(db_session, "Synthetic Hidden")
    consultation(db_session, doctor, patient, date(2026, 12, 1), time(9))

    response = client.get(EXPORT, headers={"Accept": "application/json"})

    assert response.status_code == 401
    assert "Synthetic Hidden" not in response.text


# ---------------------------------------------------------------- T-18.2: action and download


@pytest.fixture
def export_day(monkeypatch):
    monkeypatch.setattr(record_pages, "hospital_now", lambda: datetime(2026, 12, 21, 23, 30))
    return date(2026, 12, 21)


def test_the_file_is_downloaded_as_an_attachment_named_with_the_hospitals_date(
    client, db_session, doctor, export_day
):
    patient = make_patient(db_session, "Synthetic Conceição")
    consultation(db_session, doctor, patient, date(2026, 12, 1), time(9))
    log_in(client, "synthetic.doctor")

    response = client.get(EXPORT)

    assert response.headers["content-disposition"] == (
        'attachment; filename="consultations-2026-12-21.csv"'
    )
    assert response.headers["cache-control"] == "no-store"
    # A byte order mark, so that spreadsheets on Windows read the accented name as UTF-8.
    assert response.content.startswith(b"\xef\xbb\xbfrecord_number,")
    assert "Synthetic Conceição".encode() in response.content


def test_the_records_page_offers_the_export_with_the_number_of_consultations(
    client, db_session, doctor, other_doctor
):
    patient = make_patient(db_session, "Synthetic Ana")
    consultation(db_session, doctor, patient, date(2026, 12, 1), time(9))
    consultation(db_session, doctor, patient, date(2026, 12, 8), time(9))
    consultation(db_session, other_doctor, patient, date(2026, 12, 9), time(9))
    log_in(client, "synthetic.doctor")

    page = client.get("/records", headers={"Accept": "text/html"})

    assert page.status_code == 200
    assert "under construction" not in page.text
    assert '<a href="/records/export.csv" download>Download my consultations (CSV)</a>' in page.text
    assert "You have recorded 2 consultations." in page.text
    assert "Synthetic Ana" not in page.text  # the page shows no patient data itself


@pytest.mark.parametrize(
    ("recorded", "message"),
    [
        (0, "You have not recorded any consultation yet: the file holds only the column names."),
        (1, "You have recorded 1 consultation."),
    ],
)
def test_the_records_page_states_the_count_in_words(client, db_session, doctor, recorded, message):
    patient = make_patient(db_session, "Synthetic Ana")
    for day in range(recorded):
        consultation(db_session, doctor, patient, date(2026, 12, 1 + day), time(9))
    log_in(client, "synthetic.doctor")

    assert message in client.get("/records", headers={"Accept": "text/html"}).text


def test_the_records_page_of_a_doctor_account_without_a_profile_offers_an_empty_file(
    client, db_session
):
    account(db_session, "synthetic.unlinked", Role.DOCTOR)
    log_in(client, "synthetic.unlinked")

    page = client.get("/records", headers={"Accept": "text/html"})

    assert "You have not recorded any consultation yet" in page.text


@pytest.mark.parametrize("role", [Role.RECEPTIONIST, Role.ADMINISTRATOR], ids=str)
def test_the_records_page_and_its_action_are_refused_to_other_roles(client, db_session, role):
    account(db_session, f"synthetic.{role.value}", role)
    log_in(client, f"synthetic.{role.value}")

    page = client.get("/records", headers={"Accept": "text/html"})

    assert page.status_code == 403
    assert "/records/export.csv" not in page.text
