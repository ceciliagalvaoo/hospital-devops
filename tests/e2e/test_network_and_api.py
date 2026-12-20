"""Browser tests that control the network or prepare their data through the JSON API (Lab 12,
Task 5, #379).

The pages are rendered on the server and send no requests from JavaScript, so there is no
loading or empty state to mock. The network is used instead to check what a form sends, what
the user sees while the server is slow, and that the pages work when the stylesheet cannot be
loaded. Synthetic data only; the fixtures delete the appointments, patients, profile and account.
"""

import time
from datetime import date, timedelta
from datetime import time as clock
from urllib.parse import parse_qs

import pytest
from playwright.sync_api import Page, Route, expect
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.csrf import CSRF_HEADER
from app.models import Appointment, AppointmentStatus, Patient, Role
from app.models.patient import RECORD_NUMBER_PREFIX as PREFIX
from tests.e2e.browser import register_patient
from tests.e2e.pages import AppointmentForm, AppointmentsPage

pytestmark = pytest.mark.e2e

DOCTOR = "Dr Synthetic Edit (Cardiology)"  # the doctor_profile fixture: Monday 08:00-12:00


def next_monday() -> date:
    """A Monday at least two days ahead, so it has not passed in the hospital's time zone."""
    today = date.today()
    days_ahead = (7 - today.weekday()) % 7
    if days_ahead < 2:
        days_ahead += 7
    return today + timedelta(days=days_ahead)


def book(page: Page, patient: str, day: date, start: str) -> None:
    AppointmentForm(page).open_new().fill(
        patient=patient, doctor=DOCTOR, day=day, start=start, reason="Follow-up visit"
    ).book()
    AppointmentsPage(page).wait_for("booked")


def stored(db_engine, patient_name: str) -> list[tuple]:
    with Session(db_engine) as session:
        rows = session.execute(
            select(Appointment.start_time, Appointment.reason, Appointment.status)
            .join(Patient)
            .where(Patient.full_name == patient_name)
        )
        return [tuple(row) for row in rows]


# ---------------------------------------------------------------- what the page sends


def test_the_edit_form_sends_only_the_fields_that_may_change(
    signed_in, patient_name, booked_appointments, db_engine
):
    monday = next_monday()
    page = signed_in(Role.RECEPTIONIST)
    name = f"{patient_name} Ana"
    book(page, f"{name} ({register_patient(page, name)})", monday, "09:00")
    appointments, form = AppointmentsPage(page).open(), AppointmentForm(page)
    appointments.change_link(name, monday, "09:00").click()
    form.fill(start="10:30")

    # Wait for the request before the click that sends it, and read it afterwards.
    with page.expect_request(
        lambda request: request.method == "POST" and request.url.endswith("/edit")
    ) as sent:
        form.save()
    fields = parse_qs(sent.value.post_data, keep_blank_values=True)

    # The patient is not a field of the form: the browser cannot move the appointment to
    # another patient. The CSRF token goes with the form.
    assert sorted(fields) == [
        "appointment_date",
        "csrf_token",
        "doctor_id",
        "reason",
        "start_time",
    ]
    assert fields["start_time"] == ["10:30"]
    assert fields["doctor_id"] == [str(booked_appointments)]
    appointments.wait_for("updated")
    assert stored(db_engine, name) == [
        (clock(10, 30), "Follow-up visit", AppointmentStatus.SCHEDULED)
    ]


# ---------------------------------------------------------------- a slow server


def test_a_slow_save_is_sent_once_and_its_result_shown(
    signed_in, patient_name, booked_appointments, db_engine
):
    """The server answers the save after two seconds. The test asserts states, not time: the
    page waits, the confirmation appears, and the browser sent exactly one save."""
    monday = next_monday()
    page = signed_in(Role.RECEPTIONIST)
    name = f"{patient_name} Bruno"
    book(page, f"{name} ({register_patient(page, name)})", monday, "09:00")
    saves = []

    def slow(route: Route) -> None:
        if route.request.method == "POST":
            saves.append(route.request.url)
            time.sleep(2)  # inside the route handler, standing in for a slow server
        route.continue_()

    page.route("**/appointments/*/edit", slow)
    appointments, form = AppointmentsPage(page).open(), AppointmentForm(page)
    appointments.change_link(name, monday, "09:00").click()
    form.fill(reason="Moved at the patient's request").save()

    appointments.wait_for("updated")
    expect(appointments.confirmation).to_contain_text("Reason: Moved at the patient's request")
    assert len(saves) == 1
    assert stored(db_engine, name) == [
        (clock(9), "Moved at the patient's request", AppointmentStatus.SCHEDULED)
    ]


# ---------------------------------------------------------------- a failed resource


def test_the_pages_work_without_their_stylesheet(signed_in, patient_name, booked_appointments):
    """The stylesheet fails to load: the labels, buttons and messages are in the HTML, so a
    receptionist can still book and read the confirmation."""
    page = signed_in(Role.RECEPTIONIST)
    blocked = []

    def fail(route: Route) -> None:
        blocked.append(route.request.url)
        route.abort("failed")

    page.route("**/static/styles.css", fail)
    name = f"{patient_name} Carla"
    patient = f"{name} ({register_patient(page, name)})"
    book(page, patient, next_monday(), "11:00")

    assert blocked, "the stylesheet was requested and blocked"
    expect(AppointmentsPage(page).confirmation).to_contain_text(f"Appointment booked: {patient}")
    assert page.evaluate("getComputedStyle(document.body).fontFamily") != "system-ui"


# ---------------------------------------------------------------- data through the API


def test_an_appointment_booked_through_the_api_is_changed_in_the_browser(
    signed_in, patient_name, booked_appointments, db_engine
):
    """The patient and the appointment are created through the JSON API with the browser's own
    session (page.request shares its cookies), in milliseconds instead of two forms; the
    browser then does only what the test is about."""
    monday = next_monday()
    page = signed_in(Role.RECEPTIONIST)
    token = page.request.get("/auth/csrf").json()["csrf_token"]
    headers = {CSRF_HEADER: token, "Accept": "application/json"}
    name = f"{patient_name} Daniel"
    patient = page.request.post(
        "/api/patients", form={"full_name": name, "date_of_birth": "1990-05-17"}, headers=headers
    )
    assert patient.status == 201, patient.text()
    booked = page.request.post(
        "/api/appointments",
        form={
            # The API identifies patients by record number, derived from the id (P-000123).
            "patient_id": str(int(patient.json()["record_number"].removeprefix(PREFIX))),
            "doctor_id": str(booked_appointments),
            "appointment_date": monday.isoformat(),
            "start_time": "08:30",
            "reason": "Booked through the API",
        },
        headers=headers,
    )
    assert booked.status == 201, booked.text()

    appointments, form = AppointmentsPage(page).open(), AppointmentForm(page)
    expect(appointments.row(name)).to_contain_text("Booked through the API")
    appointments.change_link(name, monday, "08:30").click()
    form.fill(start="11:30").save()

    appointments.wait_for("updated")
    expect(appointments.highlighted_row).to_contain_text(name)
    assert stored(db_engine, name) == [
        (clock(11, 30), "Booked through the API", AppointmentStatus.SCHEDULED)
    ]
