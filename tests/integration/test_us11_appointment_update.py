"""Acceptance and access tests of US-11, update an appointment (T-11.3, #90): conflicts,
unchanged slots, inactive patients and doctors, and denied doctor access.

Every case runs through both ways of changing an appointment: the JSON API
(`POST /api/appointments/<id>`) and the edit form (`POST /appointments/<id>/edit`), by a
receptionist and an administrator. Synthetic data only; the hospital clock is fixed.
"""

import re
from datetime import date, datetime, time
from html import unescape

import pytest
from fastapi.testclient import TestClient

from app.access import NOT_AUTHENTICATED, NOT_PERMITTED
from app.appointments import MESSAGES, NOT_UPDATABLE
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
from app.routes import appointment_pages, appointments
from tests.csrf import csrf_headers

PASSWORD = "synthetic-password"
HTML = {"Accept": "text/html"}
JSON = {"Accept": "application/json"}
CHANNELS = ["api", "page"]
ALLOWED_ROLES = [Role.RECEPTIONIST, Role.ADMINISTRATOR]
NOW = datetime(2027, 2, 26, 10, 0)  # the hospital clock: Friday 26 February 2027
MONDAY = date(2027, 3, 1)
NEXT_MONDAY = date(2027, 3, 8)


@pytest.fixture
def client(db_session, monkeypatch):
    for module in (appointments, appointment_pages):
        monkeypatch.setattr(module, "hospital_now", lambda: NOW)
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


def registered_doctor(db_session, login: str, name: str, *days: Weekday) -> Doctor:
    profile = Doctor(
        account=account(db_session, login, Role.DOCTOR),
        full_name=name,
        specialisation=Specialisation.CARDIOLOGY,
    )
    profile.availability = [
        AvailabilityRange(weekday=day, start_time=time(8), end_time=time(12))
        for day in days or (Weekday.MONDAY,)
    ]
    db_session.add(profile)
    db_session.commit()
    return profile


def book(db_session, patient, doctor, hour=9, day=MONDAY, status=AppointmentStatus.SCHEDULED):
    booked = Appointment(
        patient=patient,
        doctor=doctor,
        appointment_date=day,
        start_time=time(hour),
        reason="Synthetic follow-up",
        status=status,
    )
    db_session.add(booked)
    db_session.commit()
    return booked


@pytest.fixture
def clinic(db_session) -> dict:
    """Two doctors working on Monday mornings; a patient with an appointment at 09:00 with the
    first, and another patient holding 10:00 with the same doctor."""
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
        "appointment": book(db_session, patient, doctor, 9),
        "taken": book(db_session, other, doctor, 10),
    }


@pytest.fixture
def staff(client, db_session, request) -> StaffAccount:
    """A receptionist or an administrator, logged in: ``request.param`` is the role."""
    member = account(db_session, f"synthetic.{request.param.value}", request.param)
    log_in(client, member.login)
    return member


def form(appointment: Appointment, **fields) -> dict[str, str]:
    return {
        "doctor_id": str(appointment.doctor_id),
        "appointment_date": appointment.appointment_date.isoformat(),
        "start_time": appointment.start_time.isoformat("minutes"),
        "reason": appointment.reason,
    } | fields


def change(client, channel: str, appointment_id: int, data: dict):
    headers = csrf_headers(client)
    if channel == "api":
        return client.post(f"/api/appointments/{appointment_id}", data=data, headers=headers | JSON)
    return client.post(
        f"/appointments/{appointment_id}/edit",
        data=data,
        headers=headers | HTML,
        follow_redirects=False,
    )


def succeeded(response, channel: str, appointment_id: int) -> bool:
    if channel == "api":
        return response.status_code == 200
    location = response.headers.get("location", "")
    return response.status_code == 303 and location == f"/appointments?updated={appointment_id}"


def refused_with(response, channel: str, errors: dict[str, str]) -> bool:
    """HTTP 422 with exactly these messages, by field (API) or in the error summary (page)."""
    if response.status_code != 422:
        return False
    if channel == "api":
        return response.json()["errors"] == errors
    summary = re.search(r'id="error-summary".*?</ul>', unescape(response.text), re.S).group(0)
    shown = dict(re.findall(r'<a href="#([a-z_]+)">([^<]+)</a>', summary))
    return shown == errors


def stored(db_session, appointment: Appointment) -> tuple:
    db_session.expire_all()
    return (
        appointment.patient_id,
        appointment.doctor_id,
        appointment.appointment_date,
        appointment.start_time,
        appointment.reason,
        appointment.status,
    )


# ---------------------------------------------------------------- a valid change is saved


@pytest.mark.parametrize("channel", CHANNELS)
@pytest.mark.parametrize("staff", ALLOWED_ROLES, ids=str, indirect=True)
def test_a_new_free_slot_within_the_availability_is_saved(
    client, db_session, staff, clinic, channel
):
    appointment = clinic["appointment"]
    data = form(
        appointment,
        doctor_id=str(clinic["second"].id),
        appointment_date=NEXT_MONDAY.isoformat(),
        start_time="11:30",
        reason="Synthetic second opinion",
    )

    response = change(client, channel, appointment.id, data)

    assert succeeded(response, channel, appointment.id)
    # The same appointment, still scheduled, for the same patient, in its new slot.
    assert stored(db_session, appointment) == (
        clinic["patient"].id,
        clinic["second"].id,
        NEXT_MONDAY,
        time(11, 30),
        "Synthetic second opinion",
        AppointmentStatus.SCHEDULED,
    )


@pytest.mark.parametrize("channel", CHANNELS)
@pytest.mark.parametrize("staff", [Role.RECEPTIONIST], ids=str, indirect=True)
def test_the_old_slot_is_released_and_can_be_booked(client, db_session, staff, clinic, channel):
    appointment = clinic["appointment"]
    change(client, channel, appointment.id, form(appointment, start_time="11:00"))

    rebooked = client.post(
        "/api/appointments",
        data={
            "patient_id": str(clinic["other"].id),
            "doctor_id": str(clinic["doctor"].id),
            "appointment_date": MONDAY.isoformat(),
            "start_time": "09:00",
            "reason": "Synthetic check-up",
        },
        headers=csrf_headers(client) | JSON,
    )

    assert rebooked.status_code == 201


# ---------------------------------------------------------------- refused changes


@pytest.mark.parametrize("channel", CHANNELS)
@pytest.mark.parametrize("staff", ALLOWED_ROLES, ids=str, indirect=True)
@pytest.mark.parametrize(
    ("fields", "errors"),
    [
        ({"start_time": "10:00"}, {"start_time": MESSAGES["slot_taken"]}),
        ({"start_time": "12:00"}, {"start_time": MESSAGES["outside_availability"]}),
        ({"appointment_date": "2027-03-02"}, {"start_time": MESSAGES["outside_availability"]}),
        ({"appointment_date": "2027-02-22"}, {"appointment_date": MESSAGES["date_past"]}),
    ],
    ids=["conflict", "after the hours", "another weekday", "past"],
)
def test_a_conflicting_or_unavailable_slot_is_refused_with_the_reason(
    client, db_session, staff, clinic, channel, fields, errors
):
    appointment = clinic["appointment"]
    before = stored(db_session, appointment)

    response = change(client, channel, appointment.id, form(appointment, **fields))

    assert refused_with(response, channel, errors)
    assert stored(db_session, appointment) == before


@pytest.mark.parametrize("channel", CHANNELS)
@pytest.mark.parametrize("staff", [Role.RECEPTIONIST], ids=str, indirect=True)
def test_moving_to_another_doctors_booked_slot_is_refused(
    client, db_session, staff, clinic, channel
):
    book(db_session, clinic["other"], clinic["second"], 9)
    appointment = clinic["appointment"]
    before = stored(db_session, appointment)

    response = change(
        client, channel, appointment.id, form(appointment, doctor_id=str(clinic["second"].id))
    )

    assert refused_with(response, channel, {"start_time": MESSAGES["slot_taken"]})
    assert stored(db_session, appointment) == before


@pytest.mark.parametrize("channel", CHANNELS)
@pytest.mark.parametrize("staff", ALLOWED_ROLES, ids=str, indirect=True)
@pytest.mark.parametrize("who", ["patient", "doctor"])
def test_an_inactive_patient_or_doctor_is_refused_with_the_reason(
    client, db_session, staff, clinic, channel, who
):
    clinic[who].is_active = False
    db_session.commit()
    appointment = clinic["appointment"]
    before = stored(db_session, appointment)

    response = change(client, channel, appointment.id, form(appointment, reason="Synthetic"))

    assert refused_with(response, channel, {f"{who}_id": MESSAGES[f"{who}_unavailable"]})
    assert stored(db_session, appointment) == before


@pytest.mark.parametrize("channel", CHANNELS)
@pytest.mark.parametrize("staff", [Role.RECEPTIONIST], ids=str, indirect=True)
def test_moving_to_an_inactive_doctor_is_refused(client, db_session, staff, clinic, channel):
    clinic["second"].is_active = False
    db_session.commit()
    appointment = clinic["appointment"]

    response = change(
        client, channel, appointment.id, form(appointment, doctor_id=str(clinic["second"].id))
    )

    assert refused_with(response, channel, {"doctor_id": MESSAGES["doctor_unavailable"]})
    assert stored(db_session, appointment)[1] == clinic["doctor"].id


@pytest.mark.parametrize("channel", CHANNELS)
@pytest.mark.parametrize("staff", [Role.RECEPTIONIST], ids=str, indirect=True)
@pytest.mark.parametrize("status", [AppointmentStatus.COMPLETED, AppointmentStatus.CANCELLED])
def test_a_completed_or_cancelled_appointment_cannot_be_changed(
    client, db_session, staff, clinic, channel, status
):
    done = book(db_session, clinic["patient"], clinic["doctor"], 11, status=status)

    response = change(client, channel, done.id, form(done, start_time="11:30"))

    assert response.status_code == 409
    assert NOT_UPDATABLE[status] in unescape(response.text)
    assert stored(db_session, done)[3] == time(11)


# ---------------------------------------------------------------- the unchanged slot


@pytest.mark.parametrize("channel", CHANNELS)
@pytest.mark.parametrize("staff", ALLOWED_ROLES, ids=str, indirect=True)
def test_saving_without_changing_the_slot_does_not_conflict_with_itself(
    client, db_session, staff, clinic, channel
):
    appointment = clinic["appointment"]

    response = change(client, channel, appointment.id, form(appointment, reason="Synthetic"))

    assert succeeded(response, channel, appointment.id)
    assert stored(db_session, appointment)[2:5] == (MONDAY, time(9), "Synthetic")


@pytest.mark.parametrize("channel", CHANNELS)
@pytest.mark.parametrize("staff", [Role.RECEPTIONIST], ids=str, indirect=True)
def test_an_unchanged_slot_is_kept_after_the_doctor_stopped_working_then(
    client, db_session, staff, clinic, channel
):
    doctor = clinic["doctor"]
    doctor.availability = [
        AvailabilityRange(weekday=Weekday.TUESDAY, start_time=time(8), end_time=time(12))
    ]
    db_session.commit()
    appointment = clinic["appointment"]

    kept = change(client, channel, appointment.id, form(appointment, reason="Synthetic"))
    moved = change(client, channel, appointment.id, form(appointment, start_time="09:30"))

    # The availability change applies to new and moved slots only (US-13).
    assert succeeded(kept, channel, appointment.id)
    assert refused_with(moved, channel, {"start_time": MESSAGES["outside_availability"]})
    assert stored(db_session, appointment)[3:5] == (time(9), "Synthetic")


@pytest.mark.parametrize("channel", CHANNELS)
@pytest.mark.parametrize("staff", [Role.RECEPTIONIST], ids=str, indirect=True)
def test_moving_within_the_same_day_and_doctor_is_not_a_conflict_with_itself(
    client, db_session, staff, clinic, channel
):
    appointment = clinic["appointment"]

    response = change(client, channel, appointment.id, form(appointment, start_time="09:30"))

    assert succeeded(response, channel, appointment.id)
    assert stored(db_session, appointment)[3] == time(9, 30)


# ---------------------------------------------------------------- denied access


@pytest.mark.parametrize("channel", CHANNELS)
@pytest.mark.parametrize("own", [True, False], ids=["own appointment", "other doctor"])
def test_doctors_are_refused(client, db_session, clinic, channel, own):
    login = "synthetic.doctor" if own else "synthetic.doctor.two"
    log_in(client, login)
    appointment = clinic["appointment"]
    before = stored(db_session, appointment)

    response = change(client, channel, appointment.id, form(appointment, start_time="11:00"))

    assert response.status_code == 403
    if channel == "api":
        assert response.json() == {"detail": NOT_PERMITTED}
    else:
        assert "Access denied" in response.text
    assert stored(db_session, appointment) == before


def test_doctors_cannot_open_the_edit_form(client, clinic):
    log_in(client, "synthetic.doctor")

    response = client.get(f"/appointments/{clinic['appointment'].id}/edit", headers=HTML)

    assert response.status_code == 403
    assert "Save changes" not in response.text
    assert "Synthetic Target Patient" not in response.text


@pytest.mark.parametrize("channel", CHANNELS)
def test_a_change_without_a_session_is_refused(client, db_session, clinic, channel):
    appointment = clinic["appointment"]
    before = stored(db_session, appointment)

    response = change(client, channel, appointment.id, form(appointment, start_time="11:00"))

    assert response.status_code == 401
    if channel == "api":
        assert response.json() == {"detail": NOT_AUTHENTICATED}
    else:
        assert "Please log in to continue." in response.text
    assert stored(db_session, appointment) == before


@pytest.mark.parametrize("channel", CHANNELS)
def test_a_deactivated_receptionist_can_no_longer_change(client, db_session, clinic, channel):
    receptionist = account(db_session, "synthetic.receptionist", Role.RECEPTIONIST)
    administrator = account(db_session, "synthetic.administrator", Role.ADMINISTRATOR)
    log_in(client, receptionist.login)
    with TestClient(app) as admin:
        log_in(admin, administrator.login)
        url = f"/api/staff/{receptionist.id}/deactivate"
        assert admin.post(url, headers=csrf_headers(admin)).status_code == 200
    appointment = clinic["appointment"]

    response = change(client, channel, appointment.id, form(appointment, start_time="11:00"))

    assert response.status_code == 401
    assert stored(db_session, appointment)[3] == time(9)
