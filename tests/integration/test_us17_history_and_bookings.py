"""Acceptance tests of US-17, deactivate a patient: the patient's historical appointments and
medical records are retained, and new bookings for the patient are refused (T-17.4, #51).

Every case runs after a deactivation through the JSON API and through the confirmation page.
Bookings are tried through the API (`POST /api/appointments`) and the booking form
(`POST /appointments/new`), by a receptionist and an administrator. Synthetic data only; the
hospital clock is fixed.
"""

import re
from datetime import date, datetime, time

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.appointments import MESSAGES
from app.db import get_session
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
from app.routes import appointment_pages, appointments, patient_pages
from tests.csrf import csrf_headers

PASSWORD = "synthetic-password"
HTML = {"Accept": "text/html"}
JSON = {"Accept": "application/json"}
CHANNELS = ["api", "page"]
NOW = datetime(2027, 2, 26, 10, 0)  # the hospital clock: Friday 26 February 2027
TODAY = NOW.date()
PAST_MONDAY = date(2027, 2, 15)
NEXT_MONDAY = date(2027, 3, 1)


@pytest.fixture
def client(db_session, monkeypatch):
    for module in (appointments, appointment_pages, patient_pages):
        monkeypatch.setattr(module, "hospital_now", lambda: NOW)
    app.dependency_overrides[get_session] = lambda: db_session
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.pop(get_session, None)


def browser() -> TestClient:
    """Another browser, with its own cookies, sharing the overridden database session."""
    return TestClient(app)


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
        AvailabilityRange(weekday=day, start_time=time(8), end_time=time(12))
        for day in (Weekday.MONDAY, Weekday.FRIDAY)
    ]
    db_session.add(profile)
    db_session.commit()
    return profile


def appointment(db_session, patient, doctor, day, hour, status=AppointmentStatus.SCHEDULED):
    booked = Appointment(
        patient=patient,
        doctor=doctor,
        appointment_date=day,
        start_time=time(hour),
        reason=f"Synthetic reason {day} {hour}",
        status=status,
    )
    db_session.add(booked)
    db_session.commit()
    return booked


def completed_with_record(db_session, patient, doctor, hour: int, diagnosis: str) -> Appointment:
    done = appointment(db_session, patient, doctor, PAST_MONDAY, hour, AppointmentStatus.COMPLETED)
    db_session.add(
        MedicalRecord(
            appointment_id=done.id,
            patient=patient,
            doctor=doctor,
            visit_date=PAST_MONDAY,
            diagnosis=diagnosis,
            notes="Synthetic notes",
        )
    )
    db_session.commit()
    return done


@pytest.fixture
def clinic(db_session) -> dict:
    """A patient with a history: two completed appointments with their records, by two
    doctors; a cancelled one; one scheduled today and one next week; and another patient."""
    doctor = registered_doctor(db_session, "synthetic.doctor", "Dr Synthetic One")
    second = registered_doctor(db_session, "synthetic.doctor.two", "Dr Synthetic Two")
    patient = Patient(full_name="Synthetic Target Patient", date_of_birth=date(1990, 5, 17))
    other = Patient(full_name="Synthetic Other Patient", date_of_birth=date(1985, 3, 9))
    db_session.add_all([patient, other])
    db_session.commit()
    return {
        "doctor": doctor,
        "second": second,
        "patient": patient,
        "other": other,
        "completed": completed_with_record(
            db_session, patient, doctor, 9, "Synthetic diagnosis one"
        ),
        "completed_second": completed_with_record(
            db_session, patient, second, 10, "Synthetic diagnosis two"
        ),
        "cancelled": appointment(
            db_session, patient, doctor, PAST_MONDAY, 11, AppointmentStatus.CANCELLED
        ),
        "today": appointment(db_session, patient, doctor, TODAY, 11),
        "next_week": appointment(db_session, patient, doctor, NEXT_MONDAY, 9),
    }


def deactivate(db_session, patient: Patient, channel: str) -> None:
    receptionist = account(db_session, f"synthetic.deactivating.{channel}", Role.RECEPTIONIST)
    with browser() as desk:
        log_in(desk, receptionist.login)
        headers = csrf_headers(desk)
        if channel == "api":
            url = f"/api/patients/{patient.id}/deactivate"
            assert desk.post(url, headers=headers | JSON).status_code == 200
        else:
            url = f"/patients/{patient.id}/deactivate"
            response = desk.post(url, headers=headers | HTML, follow_redirects=False)
            assert response.status_code == 303
    db_session.expire_all()
    assert not patient.is_active


def history(db_session, patient: Patient) -> list[tuple]:
    """Every appointment of the patient and its record, as the database holds them."""
    db_session.expire_all()
    rows = db_session.execute(
        select(Appointment, MedicalRecord)
        .outerjoin(MedicalRecord, MedicalRecord.appointment_id == Appointment.id)
        .where(Appointment.patient_id == patient.id)
        .order_by(Appointment.id)
    ).all()
    return [
        (
            item.id,
            item.doctor_id,
            item.appointment_date,
            item.start_time,
            item.reason,
            item.status,
            record and (record.doctor_id, record.visit_date, record.diagnosis, record.notes),
        )
        for item, record in rows
    ]


def appointment_count(db_session) -> int:
    return db_session.scalar(select(func.count()).select_from(Appointment))


IDS = ("completed", "completed_second", "cancelled", "today", "next_week")


# ---------------------------------------------------------------- the history is retained


@pytest.mark.parametrize("channel", CHANNELS)
def test_every_appointment_and_medical_record_of_the_patient_is_retained(
    db_session, client, clinic, channel
):
    before = history(db_session, clinic["patient"])
    assert len(before) == 5

    deactivate(db_session, clinic["patient"], channel)

    # Completed (with their records, by two doctors), cancelled and scheduled appointments,
    # exactly as they were: deactivation cancels nothing and deletes nothing.
    assert history(db_session, clinic["patient"]) == before


@pytest.mark.parametrize("channel", CHANNELS)
def test_the_treating_doctors_still_read_the_record_and_the_whole_history(
    db_session, client, clinic, channel
):
    deactivate(db_session, clinic["patient"], channel)
    patient = clinic["patient"]

    for login in ("synthetic.doctor", "synthetic.doctor.two"):
        with browser() as doctor:
            log_in(doctor, login)
            assert doctor.get(f"/api/patients/{patient.id}", headers=JSON).status_code == 200
            read = doctor.get(f"/api/patients/{patient.id}/medical-history", headers=JSON).json()
            assert read["patient"]["is_active"] is False
            diagnoses = [record["diagnosis"] for record in read["records"]]
            assert diagnoses == ["Synthetic diagnosis one", "Synthetic diagnosis two"]
            page = doctor.get(f"/records/patients/{patient.id}/history", headers=HTML).text
            assert "Synthetic diagnosis one" in page
            assert "Synthetic diagnosis two" in page


@pytest.mark.parametrize("channel", CHANNELS)
def test_the_doctor_can_still_complete_a_booked_appointment(db_session, client, clinic, channel):
    deactivate(db_session, clinic["patient"], channel)
    log_in(client, "synthetic.doctor")

    recorded = client.post(
        f"/api/appointments/{clinic['today'].id}/consultation",
        data={"visit_date": TODAY.isoformat(), "diagnosis": "Synthetic", "notes": "Synthetic"},
        headers=csrf_headers(client) | JSON,
    )

    assert recorded.status_code == 201
    db_session.expire_all()
    assert clinic["today"].status is AppointmentStatus.COMPLETED


@pytest.mark.parametrize("channel", CHANNELS)
def test_the_reception_still_sees_and_can_cancel_the_patients_appointments(
    db_session, client, clinic, channel
):
    deactivate(db_session, clinic["patient"], channel)
    log_in(client, account(db_session, "synthetic.receptionist", Role.RECEPTIONIST).login)

    listed = {item["id"] for item in client.get("/api/appointments", headers=JSON).json()}
    assert {clinic[key].id for key in IDS} <= listed
    page = client.get("/appointments", headers=HTML).text
    rows = [r for r in re.findall(r"<tr[^>]*>\s*<td.*?</tr>", page, re.S) if "Target" in r]
    assert len(rows) == 5
    assert all('<span class="status-inactive">Inactive</span>' in row for row in rows)

    response = client.post(
        f"/api/appointments/{clinic['next_week'].id}/cancel", headers=csrf_headers(client) | JSON
    )
    assert response.status_code == 200


# ---------------------------------------------------------------- new bookings are refused


def book(client, channel: str, data: dict):
    if channel == "api":
        return client.post("/api/appointments", data=data, headers=csrf_headers(client) | JSON)
    form = client.get("/appointments/new", headers=HTML).text
    token = re.search(r'name="csrf_token" value="([^"]+)"', form).group(1)
    return client.post(
        "/appointments/new",
        data=data | {"csrf_token": token},
        headers=HTML,
        follow_redirects=False,
    )


def booking(patient: Patient, doctor: Doctor, hour: str) -> dict:
    return {
        "patient_id": str(patient.id),
        "doctor_id": str(doctor.id),
        "appointment_date": NEXT_MONDAY.isoformat(),
        "start_time": hour,
        "reason": "Synthetic follow-up",
    }


@pytest.mark.parametrize("deactivated_by", CHANNELS)
@pytest.mark.parametrize("booked_through", CHANNELS)
@pytest.mark.parametrize("role", [Role.RECEPTIONIST, Role.ADMINISTRATOR], ids=str)
def test_a_new_booking_for_the_inactive_patient_is_refused(
    db_session, client, clinic, deactivated_by, booked_through, role
):
    log_in(client, account(db_session, f"synthetic.{role.value}.booker", role).login)
    # The same request is valid while the patient is active: only the status refuses it.
    accepted = book(client, booked_through, booking(clinic["patient"], clinic["doctor"], "10:00"))
    assert accepted.status_code in (201, 303)
    deactivate(db_session, clinic["patient"], deactivated_by)
    count = appointment_count(db_session)

    response = book(client, booked_through, booking(clinic["patient"], clinic["doctor"], "10:30"))

    assert response.status_code == 422
    if booked_through == "api":
        assert response.json()["errors"] == {"patient_id": MESSAGES["patient_unavailable"]}
    else:
        assert MESSAGES["patient_unavailable"] in response.text
    assert appointment_count(db_session) == count


@pytest.mark.parametrize("channel", CHANNELS)
def test_a_slot_released_by_a_cancellation_cannot_be_rebooked_for_the_inactive_patient(
    db_session, client, clinic, channel
):
    log_in(client, account(db_session, "synthetic.receptionist", Role.RECEPTIONIST).login)
    url = f"/api/appointments/{clinic['next_week'].id}/cancel"
    assert client.post(url, headers=csrf_headers(client) | JSON).status_code == 200
    deactivate(db_session, clinic["patient"], channel)

    response = book(client, "api", booking(clinic["patient"], clinic["doctor"], "09:00"))

    assert response.status_code == 422
    assert response.json()["errors"] == {"patient_id": MESSAGES["patient_unavailable"]}


@pytest.mark.parametrize("channel", CHANNELS)
def test_other_patients_can_still_be_booked(db_session, client, clinic, channel):
    deactivate(db_session, clinic["patient"], channel)
    log_in(client, account(db_session, "synthetic.receptionist", Role.RECEPTIONIST).login)

    response = book(client, "api", booking(clinic["other"], clinic["doctor"], "11:00"))

    assert response.status_code == 201


@pytest.mark.parametrize("channel", CHANNELS)
def test_the_booking_form_no_longer_offers_the_inactive_patient(
    db_session, client, clinic, channel
):
    log_in(client, account(db_session, "synthetic.receptionist", Role.RECEPTIONIST).login)
    assert "Synthetic Target Patient" in client.get("/appointments/new", headers=HTML).text

    deactivate(db_session, clinic["patient"], channel)
    form = client.get("/appointments/new", headers=HTML).text

    patients = re.search(r'<select id="patient_id".*?</select>', form, re.S).group(0)
    assert f'value="{clinic["patient"].id}"' not in patients
    assert "Synthetic Target Patient" not in patients
    assert "Synthetic Other Patient" in patients
