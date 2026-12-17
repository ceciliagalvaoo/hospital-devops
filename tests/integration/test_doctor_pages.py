"""Integration tests for the doctors area, the registration form and the profile (T-02.3),
the doctor-edit form (T-13.2) and the deactivation confirmation and inactive indicator (T-16.2).

Synthetic data only. The acceptance and access tests of US-02 are T-02.4 (#58), those of US-13
T-13.3 (#64), those of US-16 T-16.3 (#69) to T-16.5 (#71).
"""

import re
from datetime import date, time, timedelta
from html import unescape

import pytest
from fastapi.testclient import TestClient
from markupsafe import escape
from sqlalchemy import func, select

from app.appointments import hospital_now
from app.db import get_session
from app.doctors import MESSAGES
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

PASSWORD = "synthetic-password"
HTML = {"Accept": "text/html"}


@pytest.fixture
def client(db_session):
    app.dependency_overrides[get_session] = lambda: db_session
    with TestClient(app, headers=HTML) as test_client:
        yield test_client
    app.dependency_overrides.pop(get_session, None)


def account(db_session, login: str, role: Role = Role.DOCTOR) -> StaffAccount:
    staff = StaffAccount(login=login, role=role)
    staff.set_password(PASSWORD)
    db_session.add(staff)
    db_session.commit()
    return staff


def form_token(html: str) -> str:
    return re.search(r'name="csrf_token" value="([^"]+)"', html).group(1)


def log_in(client, db_session, role: Role) -> None:
    staff = account(db_session, f"synthetic.login.{role.value}", role)
    token = form_token(client.get("/login").text)
    data = {"login": staff.login, "password": PASSWORD, "csrf_token": token}
    assert client.post("/login", data=data, follow_redirects=False).status_code == 303


@pytest.fixture
def administrator(client, db_session):
    log_in(client, db_session, Role.ADMINISTRATOR)


def submit(client, data: dict):
    token = form_token(client.get("/login").text)
    return client.post("/doctors/new", data=data | {"csrf_token": token}, follow_redirects=False)


def valid_form(staff: StaffAccount, **fields) -> dict:
    return {
        "staff_account_id": str(staff.id),
        "full_name": "Dr Synthetic Doctor",
        "specialisation": "cardiology",
        "weekday": ["2", "0", ""],
        "start_time": ["14:00", "08:00", ""],
        "end_time": ["18:00", "12:00", ""],
    } | fields


def text_of(html: str) -> str:
    return " ".join(unescape(re.sub(r"<[^>]+>", " ", html)).split())


def tag(html: str, element: str, element_id: str) -> str:
    return re.search(rf'<{element} id="{element_id}"[^>]*>', html).group(0)


def options(html: str, select_id: str) -> list[str]:
    block = re.search(rf'<select id="{select_id}".*?</select>', html, re.S).group(0)
    return [unescape(text) for text in re.findall(r"<option[^>]*>([^<]*)</option>", block)]


def selected(html: str, select_id: str) -> str | None:
    block = re.search(rf'<select id="{select_id}".*?</select>', html, re.S).group(0)
    found = re.search(r'<option value="([^"]*)" selected>', block)
    return found.group(1) if found else None


def doctor_count(db_session) -> int:
    return db_session.scalar(select(func.count()).select_from(Doctor))


# ---------------------------------------------------------------- doctors area


def test_area_without_doctors_shows_the_link_and_an_empty_state(client, administrator):
    response = client.get("/doctors")

    assert response.status_code == 200
    assert '<a href="/doctors/new">Register a doctor</a>' in response.text
    assert "No doctors are registered yet." in response.text
    assert "under construction" not in response.text


def test_area_lists_the_doctors_by_name(client, db_session, administrator):
    for login, name, speciality in [
        ("synthetic.doctor.b", "Dr Bruno Synthetic", Specialisation.NEUROLOGY),
        ("synthetic.doctor.a", "Dr Ana Synthetic", Specialisation.GENERAL_PRACTICE),
    ]:
        db_session.add(
            Doctor(account=account(db_session, login), full_name=name, specialisation=speciality)
        )
    db_session.commit()
    ana, bruno = db_session.scalars(select(Doctor).order_by(Doctor.full_name)).all()

    page = client.get("/doctors").text

    assert "2 doctors registered." in page
    rows = [text_of(row) for row in re.findall(r"<tr>\s*<td>.*?</tr>", page, re.S)]
    assert rows == [
        "Dr Ana Synthetic General practice synthetic.doctor.a Active Deactivate",
        "Dr Bruno Synthetic Neurology synthetic.doctor.b Active Deactivate",
    ]
    # Each name links to its own profile, not only the first one.
    assert f'<a href="/doctors/{ana.id}">Dr Ana Synthetic</a>' in page
    assert f'<a href="/doctors/{bruno.id}">Dr Bruno Synthetic</a>' in page


# ---------------------------------------------------------------- registration form


def test_form_offers_only_eligible_accounts_and_the_specialisation_list(
    client, db_session, administrator
):
    account(db_session, "synthetic.doctor.free")
    taken = account(db_session, "synthetic.doctor.taken")
    db_session.add(
        Doctor(account=taken, full_name="Dr Taken", specialisation=Specialisation.CARDIOLOGY)
    )
    db_session.commit()

    page = client.get("/doctors/new").text

    assert options(page, "staff_account_id") == [
        "Choose a doctor account…",
        "synthetic.doctor.free",
    ]
    assert options(page, "specialisation")[1:] == [s.label for s in Specialisation]
    assert (
        '<label for="staff_account_id">Staff account <span class="required">(required)</span>'
        in page
    )
    assert 'aria-required="true"' in tag(page, "select", "specialisation")
    assert "autofocus" in tag(page, "select", "staff_account_id")
    assert "Every active doctor account already has a doctor profile." not in page


def test_form_has_six_labelled_availability_rows(client, administrator):
    page = client.get("/doctors/new").text

    assert page.count('<fieldset class="range">') == 6
    for row in range(1, 7):
        assert f"<legend>Range {row}</legend>" in page
        assert f'<label for="availability_{row}">Weekday</label>' in page
        assert f'<label for="start_time_{row}">Start</label>' in page
        assert 'step="1800"' in tag(page, "input", f"end_time_{row}")
    assert options(page, "availability_1")[1:] == [d.label for d in Weekday]


def test_form_says_when_no_account_is_eligible(client, administrator):
    page = client.get("/doctors/new").text

    assert "Every active doctor account already has a doctor profile." in page


def test_registration_shows_the_profile_with_a_confirmation(client, db_session, administrator):
    staff = account(db_session, "synthetic.doctor")

    response = submit(client, valid_form(staff))

    doctor = db_session.scalars(select(Doctor)).one()
    assert response.status_code == 303
    assert response.headers["location"] == f"/doctors/{doctor.id}?registered=1"
    page = text_of(client.get(response.headers["location"]).text)
    assert "Doctor registered and linked to the account synthetic.doctor." in page
    assert "Specialisation Cardiology Staff account synthetic.doctor Status Active" in page
    assert "Monday 08:00 12:00 Wednesday 14:00 18:00" in page  # ordered by day and time
    assert [(r.weekday, r.start_time) for r in doctor.availability] == [
        (Weekday.MONDAY, time(8)),
        (Weekday.WEDNESDAY, time(14)),
    ]


def test_profile_without_the_confirmation(client, db_session, administrator):
    staff = account(db_session, "synthetic.doctor")
    doctor = Doctor(
        account=staff, full_name="Dr Synthetic", specialisation=Specialisation.PSYCHIATRY
    )
    doctor.availability = [
        AvailabilityRange(weekday=Weekday.FRIDAY, start_time=time(9), end_time=time(13, 30))
    ]
    db_session.add(doctor)
    db_session.commit()

    page = text_of(client.get(f"/doctors/{doctor.id}").text)

    assert "Doctor registered" not in page
    assert "Friday 09:00 13:30" in page


def test_invalid_data_keeps_the_values_and_identifies_every_field_and_row(
    client, db_session, administrator
):
    staff = account(db_session, "synthetic.doctor")
    data = valid_form(
        staff,
        specialisation="",
        weekday=["0", "0", "2"],
        start_time=["08:00", "11:00", "14:15"],
        end_time=["12:00", "13:00", "18:00"],
    )

    response = submit(client, data)

    assert response.status_code == 422
    assert "<title>Error: Register a doctor" in response.text
    summary = re.search(r'<div class="message error" role="alert".*?</div>', response.text, re.S)
    assert [unescape(t) for t in re.findall(r'<a href="#([^"]+)">', summary.group(0))] == [
        "specialisation",
        "availability_2",
        "availability_3",
    ]
    overlap = escape(MESSAGES["range_overlap"])
    assert f'<p class="field-error" id="availability_2-error">{overlap}</p>' in response.text
    assert 'aria-invalid="true"' in tag(response.text, "input", "start_time_2")
    assert 'aria-describedby="availability_2-error"' in tag(
        response.text, "select", "availability_2"
    )
    assert "aria-invalid" not in tag(response.text, "input", "start_time_1")
    assert "autofocus" in tag(response.text, "select", "specialisation")
    assert selected(response.text, "staff_account_id") == str(staff.id)
    assert 'value="Dr Synthetic Doctor"' in tag(response.text, "input", "full_name")
    assert selected(response.text, "availability_3") == "2"
    assert 'value="14:15"' in tag(response.text, "input", "start_time_3")
    assert response.text.count('<fieldset class="range') == 6
    assert doctor_count(db_session) == 0


def test_no_range_shows_the_message_at_the_availability(client, db_session, administrator):
    staff = account(db_session, "synthetic.doctor")

    response = submit(client, valid_form(staff, weekday=[], start_time=[], end_time=[]))

    assert response.status_code == 422
    message = escape(MESSAGES["availability_missing"])
    assert f'<p class="field-error" id="availability-error">{message}</p>' in response.text
    assert "autofocus" in tag(response.text, "select", "availability_1")


@pytest.mark.parametrize("path", ["/doctors/999999", "/doctors/abc"])
def test_unknown_doctor_profiles_are_not_found(client, administrator, path):
    response = client.get(path)

    assert response.status_code == 404
    assert "Page not found" in response.text


@pytest.mark.parametrize("role", [Role.RECEPTIONIST, Role.DOCTOR])
@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", "/doctors"),
        ("GET", "/doctors/new"),
        ("POST", "/doctors/new"),
        ("GET", "/doctors/1"),
        ("GET", "/doctors/1/edit"),
        ("POST", "/doctors/1/edit"),
        ("GET", "/doctors/1/deactivate"),
        ("POST", "/doctors/1/deactivate"),
    ],
)
def test_only_administrators_open_the_doctor_pages(client, db_session, role, method, path):
    log_in(client, db_session, role)
    token = form_token(client.get("/login").text)

    response = client.request(method, path, data={"csrf_token": token}, follow_redirects=False)

    assert response.status_code == 403
    assert "Access denied" in response.text


# ---------------------------------------------------------------- edit form (T-13.2)


@pytest.fixture
def doctor(db_session) -> Doctor:
    profile = Doctor(
        account=account(db_session, "synthetic.doctor"),
        full_name="Dr Synthetic",
        specialisation=Specialisation.CARDIOLOGY,
    )
    profile.availability = [
        AvailabilityRange(weekday=Weekday.WEDNESDAY, start_time=time(14), end_time=time(18)),
        AvailabilityRange(weekday=Weekday.MONDAY, start_time=time(8), end_time=time(12)),
    ]
    db_session.add(profile)
    db_session.commit()
    return profile


def submit_edit(client, doctor: Doctor, data: dict):
    token = form_token(client.get("/login").text)
    return client.post(
        f"/doctors/{doctor.id}/edit", data=data | {"csrf_token": token}, follow_redirects=False
    )


EDIT = {
    "full_name": "Dr Updated Synthetic",
    "specialisation": "neurology",
    "weekday": ["4", "", "4"],
    "start_time": ["13:00", "", "09:00"],
    "end_time": ["17:30", "", "12:00"],
}


def test_the_profile_links_to_the_edit_form(client, administrator, doctor):
    html = client.get(f"/doctors/{doctor.id}").text

    assert f'<a href="/doctors/{doctor.id}/edit">Edit doctor details</a>' in html
    assert "Doctor details saved." not in html


def test_the_edit_form_shows_the_current_details_and_ranges(client, administrator, doctor):
    response = client.get(f"/doctors/{doctor.id}/edit")

    html = response.text
    assert response.status_code == 200
    assert "<title>Edit doctor details" in html
    assert "Dr Synthetic, staff account" in text_of(html)
    assert "The staff account cannot be changed." in text_of(html)
    assert 'name="staff_account_id"' not in html
    assert 'value="Dr Synthetic"' in tag(html, "input", "full_name")
    assert "autofocus" in tag(html, "input", "full_name")
    assert selected(html, "specialisation") == "cardiology"
    # The ranges in the order of the profile (day, then time), then empty rows up to six.
    assert [selected(html, f"availability_{n}") for n in range(1, 7)] == [
        "0",
        "2",
        None,
        None,
        None,
        None,
    ]
    assert 'value="08:00"' in tag(html, "input", "start_time_1")
    assert 'value="18:00"' in tag(html, "input", "end_time_2")
    assert 'value=""' in tag(html, "input", "start_time_3")
    assert f'action="/doctors/{doctor.id}/edit"' in html
    assert f'<a href="/doctors/{doctor.id}">Cancel</a>' in html


def test_more_ranges_than_rows_are_all_shown(client, db_session, administrator, doctor):
    doctor.availability = [
        AvailabilityRange(weekday=day, start_time=time(8), end_time=time(12)) for day in Weekday
    ]
    db_session.commit()

    html = client.get(f"/doctors/{doctor.id}/edit").text

    assert [selected(html, f"availability_{n}") for n in range(1, 8)] == [str(d) for d in range(7)]
    assert 'id="availability_8"' not in html


def test_saving_shows_the_profile_with_a_confirmation(client, db_session, administrator, doctor):
    response = submit_edit(client, doctor, EDIT)

    assert response.status_code == 303
    assert response.headers["location"] == f"/doctors/{doctor.id}?updated=1"
    page = text_of(client.get(response.headers["location"]).text)
    assert "Doctor details saved." in page
    assert "Doctor registered" not in page
    assert "Dr Updated Synthetic" in page
    assert "Specialisation Neurology Staff account synthetic.doctor Status Active" in page
    assert "Friday 09:00 12:00 Friday 13:00 17:30" in page
    assert "Monday" not in page


def test_invalid_changes_keep_the_values_and_identify_every_field_and_row(
    client, db_session, administrator, doctor
):
    data = EDIT | {"full_name": "", "end_time": ["17:30", "", "14:00"]}  # 09:00-14:00 overlaps

    response = submit_edit(client, doctor, data)

    html = response.text
    assert response.status_code == 422
    assert "<title>Error: Edit doctor details" in html
    assert "The changes were not saved. Check these fields:" in html
    assert escape(MESSAGES["name_missing"]) in html
    assert escape(MESSAGES["range_overlap"]) in html
    assert "autofocus" in tag(html, "input", "full_name")
    # The rows come back as submitted, including the empty one between them.
    assert [selected(html, f"availability_{n}") for n in range(1, 4)] == ["4", None, "4"]
    assert 'value="14:00"' in tag(html, "input", "end_time_3")
    assert (
        f'<p class="field-error" id="availability_3-error">{escape(MESSAGES["range_overlap"])}'
        in html
    )
    assert selected(html, "specialisation") == "neurology"
    db_session.expire_all()
    assert doctor.full_name == "Dr Synthetic"
    assert len(doctor.availability) == 2


def test_removing_every_range_is_refused_at_the_availability(
    client, db_session, administrator, doctor
):
    data = EDIT | {"weekday": [""], "start_time": [""], "end_time": [""]}

    response = submit_edit(client, doctor, data)

    assert response.status_code == 422
    assert escape(MESSAGES["availability_missing"]) in response.text
    assert "autofocus" in tag(response.text, "select", "availability_1")


@pytest.mark.parametrize("path", ["/doctors/999999/edit", "/doctors/abc/edit"])
def test_unknown_doctors_have_no_edit_form(client, administrator, path):
    assert client.get(path).status_code == 404
    token = form_token(client.get("/login").text)
    assert client.post(path, data={"csrf_token": token}).status_code == 404


# ---------------------------------------------------------------- half-hour rule (T-02.7)

HALF_HOUR_HINT = "Start and end on the half hour (:00 or :30)."


def assert_rows_state_the_half_hour_rule(html: str, rows: int) -> None:
    for row in range(1, rows + 1):
        hint = f'<p class="hint" id="availability_{row}-times">{HALF_HOUR_HINT}</p>'
        assert hint in html
        for field in ("start_time", "end_time"):
            time_input = tag(html, "input", f"{field}_{row}")
            assert f'aria-describedby="availability_{row}-times"' in time_input
            assert 'step="1800"' in time_input
    assert html.count(HALF_HOUR_HINT) == rows


@pytest.mark.parametrize("form", ["registration", "edit"])
def test_each_row_states_the_half_hour_rule_at_its_time_fields(
    client, db_session, administrator, doctor, form
):
    path = "/doctors/new" if form == "registration" else f"/doctors/{doctor.id}/edit"

    assert_rows_state_the_half_hour_rule(client.get(path).text, rows=6)


def test_an_invalid_row_links_both_the_rule_and_its_error(
    client, db_session, administrator, doctor
):
    data = EDIT | {"start_time": ["13:15", "", "09:00"]}

    html = submit_edit(client, doctor, data).text

    start = tag(html, "input", "start_time_1")
    assert 'aria-describedby="availability_1-times availability_1-error"' in start
    assert 'aria-invalid="true"' in start
    assert 'aria-describedby="availability_3-times"' in tag(html, "input", "start_time_3")


# ---------------------------------------------------------------- deactivation (T-16.2)


def book(db_session, doctor: Doctor, day: date, status=AppointmentStatus.SCHEDULED, hour=9):
    patient = Patient(full_name=f"Synthetic Patient {day} {hour}", date_of_birth=date(1990, 5, 17))
    db_session.add(
        Appointment(
            patient=patient,
            doctor=doctor,
            appointment_date=day,
            start_time=time(hour),
            reason="Synthetic check-up",
            status=status,
        )
    )
    db_session.commit()


def deactivate_from_the_page(client, doctor: Doctor):
    token = form_token(client.get(f"/doctors/{doctor.id}/deactivate").text)
    return client.post(
        f"/doctors/{doctor.id}/deactivate", data={"csrf_token": token}, follow_redirects=False
    )


def test_the_profile_and_the_list_link_to_the_confirmation(client, administrator, doctor):
    confirmation = f'href="/doctors/{doctor.id}/deactivate"'

    assert confirmation in client.get(f"/doctors/{doctor.id}").text
    listed = client.get("/doctors").text
    assert f'<a {confirmation} aria-label="Deactivate Dr Synthetic">Deactivate</a>' in listed


def test_the_confirmation_explains_and_counts_the_scheduled_appointments(
    client, db_session, administrator, doctor
):
    today = hospital_now().date()
    book(db_session, doctor, today)  # today counts
    book(db_session, doctor, today + timedelta(days=7))
    book(db_session, doctor, today - timedelta(days=1))  # past: not counted
    book(db_session, doctor, today + timedelta(days=8), AppointmentStatus.CANCELLED)

    response = client.get(f"/doctors/{doctor.id}/deactivate")

    assert response.status_code == 200
    page = text_of(response.text)
    assert "Deactivate Dr Synthetic (Cardiology, account synthetic.doctor)?" in page
    assert "New appointments with them are refused" in page
    assert "every appointment and the medical records are kept" in page
    assert "Dr Synthetic has 2 scheduled appointments from today. They stay booked" in page
    assert '<a href="/appointments">Appointments</a>' in response.text
    assert ">Deactivate doctor</button>" in response.text
    assert f'<a href="/doctors/{doctor.id}">Cancel</a>' in response.text
    # Opening the confirmation changes nothing.
    db_session.expire_all()
    assert doctor.is_active


def test_the_confirmation_of_a_doctor_without_scheduled_appointments(
    client, db_session, administrator, doctor
):
    book(db_session, doctor, hospital_now().date())
    page = text_of(client.get(f"/doctors/{doctor.id}/deactivate").text)
    assert "Dr Synthetic has 1 scheduled appointment from today. It stays booked" in page

    db_session.execute(Appointment.__table__.delete())
    db_session.commit()
    page = text_of(client.get(f"/doctors/{doctor.id}/deactivate").text)
    assert "Dr Synthetic has no scheduled appointments from today." in page


def test_confirming_deactivates_and_shows_the_profile_as_inactive(
    client, db_session, administrator, doctor
):
    response = deactivate_from_the_page(client, doctor)

    assert response.status_code == 303
    assert response.headers["location"] == f"/doctors/{doctor.id}?deactivated=1"
    db_session.expire_all()
    assert not doctor.is_active
    profile = client.get(response.headers["location"]).text
    assert "Dr Synthetic deactivated. New appointments with them are refused" in profile
    assert '<h1>Dr Synthetic <span class="status-inactive">Inactive</span></h1>' in profile
    assert "Deactivate doctor" not in profile  # nothing left to deactivate


def test_an_inactive_doctor_is_marked_in_the_profile_the_list_and_the_confirmation(
    client, db_session, administrator, doctor
):
    deactivate_from_the_page(client, doctor)

    profile = text_of(client.get(f"/doctors/{doctor.id}").text)
    assert "This doctor is inactive: new appointments with them are refused." in profile
    listed = client.get("/doctors").text
    row = re.search(r'<tr class="inactive">.*?</tr>', listed, re.S).group(0)
    assert text_of(row) == "Dr Synthetic Cardiology synthetic.doctor Inactive —"
    assert '<span class="status-inactive">Inactive</span>' in row
    again = client.get(f"/doctors/{doctor.id}/deactivate")
    assert "Dr Synthetic is already inactive." in text_of(again.text)
    assert "<form" not in again.text.split("<main", 1)[-1].split("</main>")[0]


def test_reception_sees_the_inactive_doctor_of_a_booked_appointment(
    client, db_session, administrator, doctor
):
    book(db_session, doctor, hospital_now().date() + timedelta(days=7))
    assert "status-inactive" not in client.get("/appointments").text

    deactivate_from_the_page(client, doctor)

    rows = re.findall(r"<tr[^>]*>\s*<td.*?</tr>", client.get("/appointments").text, re.S)
    assert len(rows) == 1
    assert 'Dr Synthetic <span class="status-inactive">Inactive</span>' in rows[0]
    assert "Scheduled" in text_of(rows[0])  # still booked


@pytest.mark.parametrize("path", ["/doctors/999999/deactivate", "/doctors/abc/deactivate"])
def test_unknown_doctors_have_no_deactivation(client, administrator, path):
    assert client.get(path).status_code == 404
