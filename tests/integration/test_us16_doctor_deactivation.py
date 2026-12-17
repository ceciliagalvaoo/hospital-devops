"""Acceptance and access tests of US-16, deactivate a doctor: deactivation, profile retention
and denied access (T-16.3, #69).

Every case runs through both ways of deactivating a doctor: the JSON API
(`POST /api/doctors/<id>/deactivate`) and the confirmation page
(`POST /doctors/<id>/deactivate`). The retention of appointments and records and the refusal of
new bookings are T-16.4 (#70). Synthetic data only.
"""

import re
from datetime import time

import pytest
from fastapi.testclient import TestClient

from app.access import NOT_AUTHENTICATED, NOT_PERMITTED
from app.db import get_session
from app.main import app
from app.models import AvailabilityRange, Doctor, Role, Specialisation, StaffAccount, Weekday
from tests.csrf import csrf_headers

PASSWORD = "synthetic-password"
HTML = {"Accept": "text/html"}
JSON = {"Accept": "application/json"}
CHANNELS = ["api", "page"]
DENIED_ROLES = [Role.RECEPTIONIST, Role.DOCTOR]


@pytest.fixture
def client(db_session):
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
        AvailabilityRange(weekday=Weekday.MONDAY, start_time=time(8), end_time=time(12)),
        AvailabilityRange(weekday=Weekday.THURSDAY, start_time=time(14), end_time=time(17)),
    ]
    db_session.add(profile)
    db_session.commit()
    return profile


@pytest.fixture
def doctor(db_session) -> Doctor:
    return registered_doctor(db_session, "synthetic.doctor", "Dr Synthetic Target")


@pytest.fixture
def administrator(client, db_session) -> StaffAccount:
    staff = account(db_session, "synthetic.administrator", Role.ADMINISTRATOR)
    log_in(client, staff.login)
    return staff


def deactivate(client, channel: str, doctor_id: int):
    headers = csrf_headers(client)
    if channel == "api":
        return client.post(f"/api/doctors/{doctor_id}/deactivate", headers=headers | JSON)
    return client.post(
        f"/doctors/{doctor_id}/deactivate", headers=headers | HTML, follow_redirects=False
    )


def succeeded(response, channel: str) -> bool:
    if channel == "api":
        return response.status_code == 200
    return response.status_code == 303 and response.headers["location"].endswith("deactivated=1")


def snapshot(db_session, doctor: Doctor) -> tuple:
    """Everything of the profile except its status, as the database holds it."""
    db_session.expire_all()
    return (
        doctor.full_name,
        doctor.specialisation,
        doctor.staff_account_id,
        doctor.account.login,
        doctor.account.is_active,
        [(r.weekday, r.start_time, r.end_time) for r in doctor.availability],
    )


def is_active(db_session, doctor: Doctor) -> bool:
    db_session.expire_all()
    return doctor.is_active


def text_of(html: str) -> str:
    return " ".join(re.sub(r"<[^>]+>", " ", html).split())


# ---------------------------------------------------------------- deactivation and retention


@pytest.mark.parametrize("channel", CHANNELS)
def test_administrators_deactivate_a_doctor_and_the_profile_is_retained(
    client, db_session, administrator, doctor, channel
):
    before = snapshot(db_session, doctor)

    response = deactivate(client, channel, doctor.id)

    assert succeeded(response, channel)
    assert not is_active(db_session, doctor)
    # Only the status changed: the name, specialisation, account and availability are kept,
    # and the doctor's account can still sign in.
    assert snapshot(db_session, doctor) == before
    with browser() as doctor_browser:
        log_in(doctor_browser, "synthetic.doctor")
        assert doctor_browser.get("/auth/me").json()["login"] == "synthetic.doctor"


@pytest.mark.parametrize("channel", CHANNELS)
def test_the_retained_profile_is_still_shown_as_inactive(
    client, db_session, administrator, doctor, channel
):
    deactivate(client, channel, doctor.id)

    profile = client.get(f"/doctors/{doctor.id}", headers=HTML)
    assert profile.status_code == 200
    page = text_of(profile.text)
    for kept in ["Dr Synthetic Target", "Cardiology", "synthetic.doctor", "Monday", "Thursday"]:
        assert kept in page
    assert "Inactive" in page
    listed = text_of(client.get("/doctors", headers=HTML).text)
    assert "Dr Synthetic Target Cardiology synthetic.doctor Inactive" in listed


@pytest.mark.parametrize("channel", CHANNELS)
def test_other_doctors_stay_active(client, db_session, administrator, doctor, channel):
    other = registered_doctor(db_session, "synthetic.doctor.other", "Dr Synthetic Other")

    deactivate(client, channel, doctor.id)

    assert not is_active(db_session, doctor)
    assert is_active(db_session, other)


@pytest.mark.parametrize("channel", CHANNELS)
def test_deactivating_an_inactive_doctor_changes_nothing(
    client, db_session, administrator, doctor, channel
):
    deactivate(client, channel, doctor.id)
    before = snapshot(db_session, doctor)

    response = deactivate(client, channel, doctor.id)

    assert succeeded(response, channel)
    assert not is_active(db_session, doctor)
    assert snapshot(db_session, doctor) == before


def test_editing_an_inactive_doctor_keeps_it_inactive(client, db_session, administrator, doctor):
    deactivate(client, "api", doctor.id)
    changes = {
        "full_name": "Dr Synthetic Renamed",
        "specialisation": "neurology",
        "weekday": ["2"],
        "start_time": ["09:00"],
        "end_time": ["12:00"],
    }

    response = client.post(
        f"/api/doctors/{doctor.id}", data=changes, headers=csrf_headers(client) | JSON
    )

    assert (response.status_code, response.json()["is_active"]) == (200, False)
    assert not is_active(db_session, doctor)


@pytest.mark.parametrize("channel", CHANNELS)
def test_an_unknown_doctor_is_not_found(client, db_session, administrator, doctor, channel):
    assert deactivate(client, channel, doctor.id + 1000).status_code == 404
    assert is_active(db_session, doctor)


# ---------------------------------------------------------------- denied access


@pytest.mark.parametrize("channel", CHANNELS)
@pytest.mark.parametrize("role", DENIED_ROLES, ids=str)
def test_receptionists_and_doctors_are_refused(client, db_session, doctor, channel, role):
    log_in(client, account(db_session, f"synthetic.{role.value}.user", role).login)

    response = deactivate(client, channel, doctor.id)

    assert response.status_code == 403
    if channel == "api":
        assert response.json() == {"detail": NOT_PERMITTED}
    else:
        assert "Access denied" in response.text
    assert is_active(db_session, doctor)


@pytest.mark.parametrize("role", DENIED_ROLES, ids=str)
def test_receptionists_and_doctors_cannot_open_the_confirmation(client, db_session, doctor, role):
    log_in(client, account(db_session, f"synthetic.{role.value}.user", role).login)

    response = client.get(f"/doctors/{doctor.id}/deactivate", headers=HTML)

    assert response.status_code == 403
    assert "Deactivate doctor</button>" not in response.text
    assert "Dr Synthetic Target" not in response.text


@pytest.mark.parametrize("channel", CHANNELS)
def test_a_doctor_cannot_deactivate_their_own_profile(client, db_session, doctor, channel):
    log_in(client, "synthetic.doctor")

    assert deactivate(client, channel, doctor.id).status_code == 403
    assert is_active(db_session, doctor)


@pytest.mark.parametrize("channel", CHANNELS)
def test_deactivation_without_a_session_is_refused(client, db_session, doctor, channel):
    response = deactivate(client, channel, doctor.id)

    assert response.status_code == 401
    if channel == "api":
        assert response.json() == {"detail": NOT_AUTHENTICATED}
    else:
        assert "Please log in to continue." in response.text
    assert is_active(db_session, doctor)


def test_the_confirmation_without_a_session_shows_the_login_page(client, doctor):
    response = client.get(f"/doctors/{doctor.id}/deactivate", headers=HTML)

    assert response.status_code == 401
    assert "Please log in to continue." in response.text
    assert "Dr Synthetic Target" not in response.text


@pytest.mark.parametrize("channel", CHANNELS)
def test_a_deactivated_administrator_can_no_longer_deactivate(client, db_session, doctor, channel):
    first = account(db_session, "synthetic.administrator.first", Role.ADMINISTRATOR)
    second = account(db_session, "synthetic.administrator.second", Role.ADMINISTRATOR)
    log_in(client, first.login)
    with browser() as other_administrator:
        log_in(other_administrator, second.login)
        url = f"/api/staff/{first.id}/deactivate"
        headers = csrf_headers(other_administrator)
        assert other_administrator.post(url, headers=headers).status_code == 200

    assert deactivate(client, channel, doctor.id).status_code == 401
    assert is_active(db_session, doctor)
