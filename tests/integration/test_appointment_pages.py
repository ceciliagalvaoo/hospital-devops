"""Integration tests for the appointments area and the booking form (T-04.4), and the
appointment list of the area (T-05.2).

Synthetic data only. The acceptance tests of US-04 through the API are T-04.5 (#78).
"""

import re
from datetime import date, datetime, time
from html import unescape

import pytest
from fastapi.testclient import TestClient
from markupsafe import escape
from sqlalchemy import func, select

import app.routes.appointment_pages as booking_pages
from app.appointments import MESSAGES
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

PASSWORD = "synthetic-password"
HTML = {"Accept": "text/html"}
NOW = datetime(2027, 2, 26, 10, 0)  # the hospital clock: Friday, before the booked Monday


@pytest.fixture
def client(db_session, monkeypatch):
    monkeypatch.setattr(booking_pages, "hospital_now", lambda: NOW)
    app.dependency_overrides[get_session] = lambda: db_session
    with TestClient(app, headers=HTML) as test_client:
        yield test_client
    app.dependency_overrides.pop(get_session, None)


def account(db_session, login: str, role: Role) -> StaffAccount:
    staff = StaffAccount(login=login, role=role)
    staff.set_password(PASSWORD)
    db_session.add(staff)
    db_session.commit()
    return staff


def form_token(html: str) -> str:
    return re.search(r'name="csrf_token" value="([^"]+)"', html).group(1)


def log_in(client, db_session, role: Role) -> None:
    staff = account(db_session, f"synthetic.login.{role.value}", role)
    data = {
        "login": staff.login,
        "password": PASSWORD,
        "csrf_token": form_token(client.get("/login").text),
    }
    assert client.post("/login", data=data, follow_redirects=False).status_code == 303


@pytest.fixture
def receptionist(client, db_session):
    log_in(client, db_session, Role.RECEPTIONIST)


def make_doctor(db_session, login: str, name: str, active: bool = True) -> Doctor:
    doctor = Doctor(
        account=account(db_session, login, Role.DOCTOR),
        full_name=name,
        specialisation=Specialisation.NEUROLOGY,
        is_active=active,
    )
    doctor.availability = [
        AvailabilityRange(weekday=Weekday.MONDAY, start_time=time(8), end_time=time(12)),
        AvailabilityRange(weekday=Weekday.WEDNESDAY, start_time=time(14), end_time=time(18)),
    ]
    db_session.add(doctor)
    db_session.commit()
    return doctor


def make_patient(db_session, name: str, active: bool = True) -> Patient:
    patient = Patient(full_name=name, date_of_birth=date(1990, 5, 17), is_active=active)
    db_session.add(patient)
    db_session.commit()
    return patient


@pytest.fixture
def doctor(db_session) -> Doctor:
    return make_doctor(db_session, "synthetic.doctor", "Dr Synthetic")


@pytest.fixture
def patient(db_session) -> Patient:
    return make_patient(db_session, "Synthetic Patient")


def submit(client, data: dict):
    token = form_token(client.get("/login").text)
    return client.post(
        "/appointments/new", data=data | {"csrf_token": token}, follow_redirects=False
    )


def booking(patient, doctor, **fields) -> dict:
    return {
        "patient_id": str(patient.id),
        "doctor_id": str(doctor.id),
        "appointment_date": "2027-03-01",
        "start_time": "09:00",
        "reason": "Synthetic follow-up",
    } | fields


def text_of(html: str) -> str:
    return " ".join(unescape(re.sub(r"<[^>]+>", " ", html)).split())


def options(html: str, select_id: str) -> list[tuple[str, str]]:
    block = re.search(rf'<select id="{select_id}".*?</select>', html, re.S).group(0)
    return [
        (value, unescape(text))
        for value, text in re.findall(r'<option value="([^"]*)"[^>]*>([^<]*)</option>', block)
    ]


def tag(html: str, element: str, element_id: str) -> str:
    return re.search(rf'<{element} id="{element_id}"[^>]*>', html).group(0)


def appointment_count(db_session) -> int:
    return db_session.scalar(select(func.count()).select_from(Appointment))


# ---------------------------------------------------------------- appointments area


@pytest.mark.parametrize("role", [Role.RECEPTIONIST, Role.ADMINISTRATOR], ids=str)
def test_the_area_links_to_the_booking_form(client, db_session, role):
    log_in(client, db_session, role)

    response = client.get("/appointments")

    assert response.status_code == 200
    assert '<a href="/appointments/new">Book an appointment</a>' in response.text
    assert "under construction" not in response.text
    assert "Appointment booked" not in response.text
    assert "No appointments are booked yet." in text_of(response.text)


def test_an_unknown_booking_shows_no_confirmation(client, receptionist):
    assert "Appointment booked" not in client.get("/appointments?booked=999999").text


# ---------------------------------------------------------------- booking form


def test_the_form_offers_only_active_patients_and_doctors_by_name(client, db_session, receptionist):
    zoe = make_patient(db_session, "zoe Synthetic")
    adam = make_patient(db_session, "Adam Synthetic")
    make_patient(db_session, "Inactive Synthetic", active=False)
    second = make_doctor(db_session, "synthetic.doctor.b", "Dr B Synthetic")
    first = make_doctor(db_session, "synthetic.doctor.a", "Dr A Synthetic")
    make_doctor(db_session, "synthetic.doctor.x", "Dr X Inactive", active=False)

    html = client.get("/appointments/new").text

    assert options(html, "patient_id") == [
        ("", "Choose a patient…"),
        (str(adam.id), f"Adam Synthetic ({adam.record_number})"),
        (str(zoe.id), f"zoe Synthetic ({zoe.record_number})"),
    ]
    assert options(html, "doctor_id") == [
        ("", "Choose a doctor…"),
        (str(first.id), "Dr A Synthetic (Neurology)"),
        (str(second.id), "Dr B Synthetic (Neurology)"),
    ]
    page = text_of(html)
    assert "Weekly availability of the doctors" in page
    assert "Dr A Synthetic: Monday 08:00–12:00, Wednesday 14:00–18:00" in page
    assert "Dr X Inactive" not in page
    assert "There are no active" not in page


def test_the_form_labels_its_fields_and_states_the_rules(client, receptionist, patient, doctor):
    html = client.get("/appointments/new").text

    assert "<title>Book an appointment" in html
    assert '<label for="appointment_date">Date <span class="required">(required)</span>' in html
    assert 'type="date"' in tag(html, "input", "appointment_date")
    start = tag(html, "input", "start_time")
    assert 'type="time"' in start and 'step="1800"' in start
    assert 'aria-describedby="start_time-hint"' in start
    assert "On the half hour (:00 or :30), within the doctor&#39;s weekly availability" in html
    assert 'maxlength="200"' in tag(html, "input", "reason")
    assert "no clinical details" in html
    assert "autofocus" in tag(html, "select", "patient_id")
    assert '<a href="/appointments">Cancel</a>' in html


def test_empty_selectors_say_what_is_missing(client, receptionist):
    page = text_of(client.get("/appointments/new").text)

    assert "There are no active patients. Register a patient first." in page
    assert "There are no active doctors. An administrator registers doctors" in page
    assert "Weekly availability of the doctors" not in page


def test_booking_shows_the_area_with_a_confirmation(
    client, db_session, receptionist, patient, doctor
):
    response = submit(client, booking(patient, doctor))

    saved = db_session.scalars(select(Appointment)).one()
    assert response.status_code == 303
    assert response.headers["location"] == f"/appointments?booked={saved.id}"
    assert saved.status is AppointmentStatus.SCHEDULED
    page = text_of(client.get(response.headers["location"]).text)
    assert (
        f"Appointment booked: Synthetic Patient ({patient.record_number}) with Dr Synthetic "
        "on Monday, 2027-03-01, from 09:00 to 09:30." in page
    )


def test_invalid_bookings_keep_the_values_and_identify_every_field(
    client, db_session, receptionist, patient, doctor
):
    data = booking(patient, doctor, start_time="12:00", reason="")

    response = submit(client, data)

    html = response.text
    assert response.status_code == 422
    assert "<title>Error: Book an appointment" in html
    assert "The appointment was not booked. Check these fields:" in html
    summary = re.search(r'<div class="message error".*?</div>', html, re.S).group(0)
    assert re.findall(r'href="#(\w+)"', summary) == ["start_time", "reason"]
    outside = escape(MESSAGES["outside_availability"])
    assert f'<p class="field-error" id="start_time-error">{outside}</p>' in html
    assert 'aria-describedby="start_time-hint start_time-error"' in tag(html, "input", "start_time")
    assert "autofocus" in tag(html, "input", "start_time")
    assert f'<option value="{patient.id}" selected>' in html
    assert f'<option value="{doctor.id}" selected>' in html
    assert 'value="2027-03-01"' in tag(html, "input", "appointment_date")
    assert appointment_count(db_session) == 0


def test_a_booked_slot_is_refused_on_the_page_with_the_conflict_explained(
    client, db_session, receptionist, patient, doctor
):
    assert submit(client, booking(patient, doctor)).status_code == 303

    response = submit(client, booking(patient, doctor, reason="Another reason"))

    assert response.status_code == 422
    assert escape(MESSAGES["slot_taken"]) in response.text
    assert appointment_count(db_session) == 1


@pytest.mark.parametrize("path", ["/appointments/new"])
@pytest.mark.parametrize("method", ["GET", "POST"])
def test_doctors_cannot_open_or_submit_the_booking_form(client, db_session, method, path):
    log_in(client, db_session, Role.DOCTOR)
    token = form_token(client.get("/login").text)

    response = client.request(method, path, data={"csrf_token": token}, follow_redirects=False)

    assert response.status_code == 403
    assert "Access denied" in response.text


def test_the_page_decides_what_has_passed_with_the_hospital_clock(
    client, db_session, receptionist, patient, doctor
):
    # The hospital clock is NOW, 2027-02-26: Monday 2027-02-22 has passed for the hospital,
    # although it is still ahead of the machine running the tests.
    response = submit(client, booking(patient, doctor, appointment_date="2027-02-22"))

    assert response.status_code == 422
    assert escape(MESSAGES["date_past"]) in response.text


# ---------------------------------------------------------------- appointment list (T-05.2)


def book_directly(db_session, patient, doctor, day, start, status=AppointmentStatus.SCHEDULED):
    appointment = Appointment(
        patient=patient,
        doctor=doctor,
        appointment_date=day,
        start_time=start,
        reason=f"Synthetic reason {start:%H%M}",
        status=status,
    )
    db_session.add(appointment)
    db_session.commit()
    return appointment


def log_in_as_doctor(client, login: str) -> None:
    data = {
        "login": login,
        "password": PASSWORD,
        "csrf_token": form_token(client.get("/login").text),
    }
    assert client.post("/login", data=data, follow_redirects=False).status_code == 303


def rows(html: str) -> list[str]:
    body = re.search(r"<tbody>(.*?)</tbody>", html, re.S).group(1)
    return [text_of(row) for row in re.findall(r"<tr[^>]*>.*?</tr>", body, re.S)]


def test_a_doctor_sees_only_their_own_appointments_with_date_time_and_status(
    client, db_session, patient, doctor
):
    other = make_doctor(db_session, "synthetic.doctor.other", "Dr Other")
    book_directly(
        db_session, patient, doctor, date(2027, 3, 3), time(14), AppointmentStatus.COMPLETED
    )
    book_directly(db_session, patient, doctor, date(2027, 3, 1), time(9, 30))
    book_directly(db_session, patient, other, date(2027, 3, 1), time(8))
    book_directly(
        db_session, patient, doctor, date(2027, 3, 1), time(9), AppointmentStatus.CANCELLED
    )
    log_in_as_doctor(client, "synthetic.doctor")

    html = client.get("/appointments").text

    record = patient.record_number
    assert "<h1>Appointments</h1>" in html  # the heading matches the navigation link
    assert "Your own appointments: only the patients booked with you." in html
    assert rows(html) == [
        f"Mon 2027-03-01 09:00–09:30 Synthetic Patient ({record}) Synthetic reason 0900 Cancelled",
        f"Mon 2027-03-01 09:30–10:00 Synthetic Patient ({record}) Synthetic reason 0930 Scheduled",
        f"Wed 2027-03-03 14:00–14:30 Synthetic Patient ({record}) Synthetic reason 1400 Completed",
    ]
    assert "3 appointments, by date and time." in html
    assert "Dr Other" not in html
    assert '<th scope="col">Doctor</th>' not in html  # the doctor's own list
    assert "/appointments/new" not in html


def test_a_doctor_without_appointments_sees_an_empty_state(client, db_session, doctor):
    log_in_as_doctor(client, "synthetic.doctor")

    page = text_of(client.get("/appointments").text)

    assert "You have no appointments." in page
    assert "no doctor profile" not in page


def test_a_doctor_account_without_a_profile_is_told_why_the_list_is_empty(client, db_session):
    log_in(client, db_session, Role.DOCTOR)

    page = text_of(client.get("/appointments").text)

    assert "Your account has no doctor profile yet" in page
    assert "You have no appointments." not in page


def test_staff_see_every_appointment_with_its_doctor(
    client, db_session, receptionist, patient, doctor
):
    other = make_doctor(db_session, "synthetic.doctor.other", "Dr Other")
    book_directly(db_session, patient, other, date(2027, 3, 1), time(8))
    booked = book_directly(db_session, patient, doctor, date(2027, 3, 1), time(9))

    html = client.get(f"/appointments?booked={booked.id}").text

    assert '<th scope="col">Doctor</th>' in html
    assert [row.split(") ")[1].split(" Synthetic reason")[0] for row in rows(html)] == [
        "Dr Other",
        "Dr Synthetic",
    ]
    assert re.search(
        r'<tr class="highlight">\s*<td class="nowrap">Mon 2027-03-01</td>'
        r'\s*<td class="nowrap">09:00',
        html,
    )


def test_doctors_never_see_a_booking_confirmation(client, db_session, patient, doctor):
    booked = book_directly(db_session, patient, doctor, date(2027, 3, 1), time(9))
    log_in_as_doctor(client, "synthetic.doctor")

    html = client.get(f"/appointments?booked={booked.id}").text

    assert "Appointment booked" not in html
    assert 'class="highlight"' not in html
