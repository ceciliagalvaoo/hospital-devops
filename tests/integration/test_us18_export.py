"""Acceptance and access tests of US-18, export authorised data (T-18.3, #123): authorisation,
excluded records, headers, escaping, empty output and spreadsheet-formula input.

The data reaches the export the way it does in use: a receptionist registers the patient and
books the appointment through the JSON API, and the doctor records the consultation through the
API or the consultation form, on a fixed hospital clock. Values the application cannot accept
(leading spaces, tabs and carriage returns, which every form strips) are written to the database
directly, to check the neutralisation behind the forms. Synthetic data only.
"""

import csv
import io
import re
from datetime import date, datetime, time

import pytest
from fastapi.testclient import TestClient

from app.access import NOT_AUTHENTICATED, NOT_PERMITTED
from app.db import get_session
from app.export import COLUMNS
from app.main import app
from app.models import (
    Appointment,
    AppointmentStatus,
    AvailabilityRange,
    Doctor,
    MedicalRecord,
    Patient,
    Role,
    Specialisation,
    StaffAccount,
    Weekday,
)
from app.models.patient import RECORD_NUMBER_PREFIX
from app.routes import appointment_pages, appointments, consultation_pages, record_pages
from tests.csrf import csrf_headers

PASSWORD = "synthetic-password"
HTML = {"Accept": "text/html"}
JSON = {"Accept": "application/json"}
EXPORT = "/records/export.csv"
BOOKING_DAY = datetime(2027, 2, 26, 10, 0)  # Friday: appointments are booked for Monday
MONDAY = date(2027, 3, 1)
NEXT_MONDAY = date(2027, 3, 8)
AFTER_THE_VISITS = datetime(2027, 3, 10, 18, 0)
BOM = b"\xef\xbb\xbf"
HEADER = ",".join(COLUMNS) + "\r\n"


class Clock:
    def __init__(self) -> None:
        self.now = BOOKING_DAY

    def __call__(self) -> datetime:
        return self.now


@pytest.fixture
def clock(monkeypatch) -> Clock:
    hospital = Clock()
    for module in (appointments, appointment_pages, consultation_pages, record_pages):
        monkeypatch.setattr(module, "hospital_now", hospital)
    return hospital


@pytest.fixture
def client(db_session, clock):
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
        specialisation=Specialisation.CARDIOLOGY,
    )
    profile.availability = [
        AvailabilityRange(weekday=Weekday.MONDAY, start_time=time(8), end_time=time(12))
    ]
    db_session.add(profile)
    db_session.commit()
    return profile


@pytest.fixture
def clinic(db_session) -> dict:
    """Two doctors working on Monday mornings and a receptionist."""
    return {
        "doctor": registered_doctor(db_session, "synthetic.doctor", "Dr Synthetic One"),
        "second": registered_doctor(db_session, "synthetic.doctor.two", "Dr Synthetic Two"),
        "receptionist": account(db_session, "synthetic.receptionist", Role.RECEPTIONIST),
    }


class Hospital:
    """The steps of the application that lead to an exported row, through its own routes."""

    def __init__(self, client, clock: Clock) -> None:
        self.client = client
        self.clock = clock

    def register(self, name: str, born: str = "1990-05-17") -> int:
        log_in(self.client, "synthetic.receptionist")
        response = self.client.post(
            "/api/patients",
            data={"full_name": name, "date_of_birth": born, "phone": "+351 912 345 678"},
            headers=csrf_headers(self.client) | JSON,
        )
        assert response.status_code == 201, response.text
        return int(response.json()["record_number"].removeprefix(RECORD_NUMBER_PREFIX))

    def book(self, patient_id: int, doctor: Doctor, day: date, start: str, reason: str) -> int:
        log_in(self.client, "synthetic.receptionist")
        self.clock.now = BOOKING_DAY
        response = self.client.post(
            "/api/appointments",
            data={
                "patient_id": str(patient_id),
                "doctor_id": str(doctor.id),
                "appointment_date": day.isoformat(),
                "start_time": start,
                "reason": reason,
            },
            headers=csrf_headers(self.client) | JSON,
        )
        assert response.status_code == 201, response.text
        return response.json()["id"]

    def record(self, doctor: Doctor, appointment_id: int, diagnosis: str, notes: str, **kw):
        """The doctor records the consultation through the API, or the form with page=True."""
        log_in(self.client, doctor.account.login)
        self.clock.now = AFTER_THE_VISITS
        visit = kw.get("visit_date", MONDAY.isoformat())
        data = {"visit_date": visit, "diagnosis": diagnosis, "notes": notes}
        if kw.get("page"):
            path, accept, expected = f"/appointments/{appointment_id}/consultation", HTML, 303
        else:
            path, accept, expected = f"/api/appointments/{appointment_id}/consultation", JSON, 201
        response = self.client.post(
            path, data=data, headers=csrf_headers(self.client) | accept, follow_redirects=False
        )
        assert response.status_code == expected, response.text

    def consultation(self, doctor, name, diagnosis="Hypertension", notes="Synthetic notes.", **kw):
        """A patient registered, booked with the doctor and seen: the record behind one row."""
        patient_id = kw.get("patient_id") or self.register(name)
        appointment_id = self.book(
            patient_id,
            doctor,
            kw.get("day", MONDAY),
            kw.get("start", "09:00"),
            kw.get("reason", "Follow-up visit"),
        )
        visit = kw.get("day", MONDAY).isoformat()
        self.record(doctor, appointment_id, diagnosis, notes, visit_date=visit, page=kw.get("page"))
        return patient_id

    def export(self, login: str = "synthetic.doctor", accept=JSON):
        log_in(self.client, login)
        return self.client.get(EXPORT, headers=accept)


@pytest.fixture
def hospital(client, clock, clinic) -> Hospital:
    return Hospital(client, clock)


def rows(response) -> list[dict[str, str]]:
    return list(csv.DictReader(io.StringIO(response.content.decode("utf-8-sig"))))


# ---------------------------------------------------------------- criterion 1: own data only


def test_a_doctor_exports_only_their_own_consultations_in_the_documented_columns(hospital, clinic):
    doctor, second = clinic["doctor"], clinic["second"]
    ana = hospital.consultation(doctor, "Synthetic Ana", "Hypertension", start="09:00")
    hospital.consultation(
        doctor, "Synthetic Bruno", "Asthma", "Inhaler twice a day.", start="10:30", page=True
    )
    # Ana's next visit is with the second doctor: her record by that doctor is not exported.
    hospital.consultation(second, None, "Second opinion", patient_id=ana, day=NEXT_MONDAY)
    hospital.consultation(second, "Synthetic Carla", "Not my patient", start="11:00")

    response = hospital.export()

    assert response.status_code == 200
    assert [(row["patient_name"], row["diagnosis"]) for row in rows(response)] == [
        ("Synthetic Ana", "Hypertension"),
        ("Synthetic Bruno", "Asthma"),
    ]
    first = rows(response)[0]
    assert first == {
        "record_number": f"{RECORD_NUMBER_PREFIX}{ana:06d}",
        "patient_name": "Synthetic Ana",
        "date_of_birth": "1990-05-17",
        "visit_date": "2027-03-01",
        "appointment_date": "2027-03-01",
        "appointment_time": "09:00",
        "reason": "Follow-up visit",
        "diagnosis": "Hypertension",
        "notes": "Synthetic notes.",
    }
    assert "912 345 678" not in response.text  # contact details are never exported


def test_the_second_doctor_exports_their_own_rows_only(hospital, clinic):
    doctor, second = clinic["doctor"], clinic["second"]
    ana = hospital.consultation(doctor, "Synthetic Ana", "First doctor's")
    hospital.consultation(second, None, "Second doctor's", patient_id=ana, day=NEXT_MONDAY)

    exported = rows(hospital.export("synthetic.doctor.two"))

    assert [row["diagnosis"] for row in exported] == ["Second doctor's"]


def test_appointments_without_a_consultation_are_not_exported(hospital, clinic, db_session):
    doctor = clinic["doctor"]
    seen = hospital.consultation(doctor, "Synthetic Seen")
    hospital.book(seen, doctor, NEXT_MONDAY, "09:00", "Scheduled, not seen yet")
    cancelled = hospital.book(
        hospital.register("Synthetic Cancelled"), doctor, MONDAY, "10:00", "Cancelled"
    )
    response = hospital.client.post(
        f"/api/appointments/{cancelled}/cancel", headers=csrf_headers(hospital.client) | JSON
    )
    assert response.status_code == 200

    exported = rows(hospital.export())

    assert [row["patient_name"] for row in exported] == ["Synthetic Seen"]
    assert db_session.query(Appointment).count() == 3


def test_a_deactivated_patients_consultations_are_still_exported(hospital, clinic):
    patient = hospital.consultation(clinic["doctor"], "Synthetic Inactive")
    log_in(hospital.client, "synthetic.receptionist")
    response = hospital.client.post(
        f"/api/patients/{patient}/deactivate", headers=csrf_headers(hospital.client) | JSON
    )
    assert response.status_code == 200

    assert [row["patient_name"] for row in rows(hospital.export())] == ["Synthetic Inactive"]


def test_a_doctor_whose_profile_was_deactivated_still_exports_their_consultations(
    hospital, clinic, db_session
):
    """Deactivating a doctor (US-16) keeps their account and their records; they still read
    their patients' histories, and still export what they recorded."""
    hospital.consultation(clinic["doctor"], "Synthetic Ana")
    clinic["doctor"].is_active = False
    db_session.commit()

    assert [row["patient_name"] for row in rows(hospital.export())] == ["Synthetic Ana"]


# ---------------------------------------------------------------- criterion 3: other roles refused


@pytest.mark.parametrize("role", [Role.RECEPTIONIST, Role.ADMINISTRATOR], ids=str)
@pytest.mark.parametrize("accept", [JSON, HTML], ids=["api-client", "browser"])
def test_receptionists_and_administrators_are_refused_the_export(
    hospital, clinic, db_session, role, accept
):
    hospital.consultation(clinic["doctor"], "Synthetic Hidden")
    login = "synthetic.receptionist"
    if role is Role.ADMINISTRATOR:
        login = account(db_session, "synthetic.administrator", role).login

    response = hospital.export(login, accept)
    page = hospital.client.get("/records", headers=HTML)

    assert response.status_code == 403
    assert "Synthetic Hidden" not in response.text and "Hypertension" not in response.text
    assert "attachment" not in response.headers.get("content-disposition", "")
    if accept is JSON:
        assert response.json() == {"detail": NOT_PERMITTED}
    assert page.status_code == 403
    assert EXPORT not in page.text


@pytest.mark.parametrize("accept", [JSON, HTML], ids=["api-client", "browser"])
def test_an_export_without_a_session_is_refused(hospital, clinic, accept):
    hospital.consultation(clinic["doctor"], "Synthetic Hidden")
    hospital.client.post("/auth/logout", headers=csrf_headers(hospital.client))

    response = hospital.client.get(EXPORT, headers=accept)

    assert response.status_code == 401
    assert "Synthetic Hidden" not in response.text
    if accept is JSON:
        assert response.json() == {"detail": NOT_AUTHENTICATED}
    else:
        assert "Please log in to continue." in response.text


def test_a_deactivated_doctor_account_can_no_longer_export(hospital, clinic, db_session):
    hospital.consultation(clinic["doctor"], "Synthetic Hidden")
    doctor_client = TestClient(app)
    log_in(doctor_client, "synthetic.doctor")
    assert doctor_client.get(EXPORT).status_code == 200
    account(db_session, "synthetic.administrator", Role.ADMINISTRATOR)
    log_in(hospital.client, "synthetic.administrator")
    response = hospital.client.post(
        f"/api/staff/{clinic['doctor'].account.id}/deactivate",
        headers=csrf_headers(hospital.client) | JSON,
    )
    assert response.status_code == 200

    refused = doctor_client.get(EXPORT, headers=JSON)

    assert refused.status_code == 401
    assert "Synthetic Hidden" not in refused.text


# ---------------------------------------------------------------- headers and empty output


def test_the_response_is_a_dated_csv_attachment_that_is_not_stored(hospital, clinic):
    hospital.consultation(clinic["doctor"], "Synthetic Ana")

    response = hospital.export()  # the hospital clock is 2027-03-10 18:00

    assert response.headers["content-type"] == "text/csv; charset=utf-8"
    assert response.headers["content-disposition"] == (
        'attachment; filename="consultations-2027-03-10.csv"'
    )
    assert response.headers["cache-control"] == "no-store"
    assert response.content.startswith(BOM + HEADER.encode())
    assert response.content.endswith(b"\r\n")
    assert response.content.count(b"\r\n") == 2  # the header and one row


def test_a_doctor_without_consultations_gets_only_the_header(hospital, clinic):
    hospital.book(hospital.register("Synthetic Booked"), clinic["doctor"], MONDAY, "09:00", "x y")
    hospital.consultation(clinic["second"], "Synthetic Seen By Another")

    response = hospital.export()

    assert response.status_code == 200
    assert response.content == BOM + HEADER.encode()
    assert rows(response) == []


def test_a_doctor_account_without_a_profile_gets_only_the_header(client, clinic, db_session):
    account(db_session, "synthetic.unlinked", Role.DOCTOR)
    log_in(client, "synthetic.unlinked")

    response = client.get(EXPORT)

    assert response.status_code == 200
    assert response.content == BOM + HEADER.encode()


# ---------------------------------------------------------------- escaping


def test_commas_quotes_line_breaks_and_accents_survive_the_round_trip(hospital, clinic):
    notes = 'Pain "7/10", left side; better at rest.\nReturn in 2 weeks, fasting.\n\nNo allergies.'
    hospital.consultation(
        clinic["doctor"],
        "Synthetic Conceição D'Ávila, Jr.",
        "Dor torácica, atípica",
        notes,
        reason='Check-up "annual", 2027',
    )

    response = hospital.export()
    (row,) = rows(response)

    assert row["patient_name"] == "Synthetic Conceição D'Ávila, Jr."
    assert row["diagnosis"] == "Dor torácica, atípica"
    assert row["reason"] == 'Check-up "annual", 2027'
    assert row["notes"] == notes
    assert b'"Pain ""7/10"", left side' in response.content  # quotes doubled inside a quoted cell
    assert "Conceição".encode() in response.content


# ---------------------------------------------------------------- criterion 2: formulas


@pytest.mark.parametrize(
    "value",
    ["=1+1", "+351 1", "-5 kg", "@SUM(A1:A9)", '=HYPERLINK("http://example.invalid","x")'],
)
@pytest.mark.parametrize("field", ["patient_name", "reason", "diagnosis", "notes"])
def test_formula_values_entered_in_the_forms_are_neutralised(hospital, clinic, field, value):
    texts = {
        "patient_name": "Synthetic Formula",
        "reason": "Follow-up visit",
        "diagnosis": "Hypertension",
        "notes": "Synthetic notes.",
    } | {field: value}
    hospital.consultation(
        clinic["doctor"],
        texts["patient_name"],
        texts["diagnosis"],
        texts["notes"],
        reason=texts["reason"],
    )

    (row,) = rows(hospital.export())

    assert row[field] == "'" + value
    others = [name for name in texts if name != field]
    assert [row[name] for name in others] == [texts[name] for name in others]


@pytest.mark.parametrize(
    "value", ["\t=1+1", "\r=1+1", "\tindented", "  =1+1", " @SUM(A1)"], ids=repr
)
def test_values_the_forms_would_strip_are_neutralised_as_well(client, clinic, db_session, value):
    """The forms strip spaces, tabs and carriage returns, so these values reach the database
    only around the application (a data import, a manual correction): the export still
    neutralises them."""
    doctor = clinic["doctor"]
    patient = Patient(full_name=value, date_of_birth=date(1990, 5, 17))
    booked = Appointment(
        patient=patient,
        doctor=doctor,
        appointment_date=MONDAY,
        start_time=time(9),
        reason=value,
        status=AppointmentStatus.COMPLETED,
    )
    db_session.add(booked)
    db_session.flush()
    db_session.add(
        MedicalRecord(
            appointment_id=booked.id,
            patient_id=patient.id,
            doctor_id=doctor.id,
            visit_date=MONDAY,
            diagnosis=value,
            notes=value,
        )
    )
    db_session.commit()
    log_in(client, "synthetic.doctor")

    (row,) = rows(client.get(EXPORT))

    for field in ("patient_name", "reason", "diagnosis", "notes"):
        assert row[field] == "'" + value, field


def test_dates_times_and_record_numbers_are_never_quoted(hospital, clinic):
    hospital.consultation(clinic["doctor"], "-Synthetic Minus")

    (row,) = rows(hospital.export())

    assert row["patient_name"] == "'-Synthetic Minus"
    for field in ("record_number", "date_of_birth", "visit_date", "appointment_date"):
        assert not row[field].startswith("'"), field
    assert re.fullmatch(r"\d{2}:\d{2}", row["appointment_time"])
