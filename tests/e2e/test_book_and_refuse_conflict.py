"""End-to-end test of US-04 in a browser: book an appointment and see a conflicting booking
refused (T-04.6). Synthetic data only; the fixtures delete the appointments, the patient, the
doctor profile and its account."""

import re
from datetime import date, timedelta

import pytest
from playwright.sync_api import expect
from sqlalchemy import select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.appointments import MESSAGES
from app.models import Appointment, AppointmentStatus, Role
from tests.e2e.browser import register_patient
from tests.e2e.pages import AppointmentForm, AppointmentsPage

pytestmark = pytest.mark.e2e

DOCTOR = "Dr Synthetic Edit (Cardiology)"  # the doctor_profile fixture: Monday 08:00-12:00


def next_monday() -> date:
    """A Monday at least two days ahead, so it has not passed in the hospital's time zone."""
    today = date.today()
    days_ahead = (7 - today.weekday()) % 7  # 0 when today is a Monday
    if days_ahead < 2:
        days_ahead += 7
    return today + timedelta(days=days_ahead)


def stored(db_engine: Engine, doctor_id: int) -> list[tuple]:
    with Session(db_engine) as session:
        rows = session.scalars(select(Appointment).where(Appointment.doctor_id == doctor_id))
        return [(a.appointment_date, a.start_time.strftime("%H:%M"), a.status) for a in rows]


@pytest.mark.ui_smoke
def test_book_an_appointment_and_refuse_a_conflicting_booking(
    signed_in, patient_name, booked_appointments, db_engine
):
    monday = next_monday()
    page = signed_in(Role.RECEPTIONIST)
    first_name, second_name = f"{patient_name} Ana", f"{patient_name} Bruno"
    first = f"{first_name} ({register_patient(page, first_name)})"
    second = f"{second_name} ({register_patient(page, second_name)})"

    # From the navigation to the form, which offers the new patients and the doctor.
    appointments, form = AppointmentsPage(page).open(), AppointmentForm(page)
    appointments.book_link.click()
    expect(page).to_have_url(re.compile(r"/appointments/new$"))
    page.get_by_text("Weekly availability of the doctors").click()
    expect(page.get_by_text("Dr Synthetic Edit: Monday 08:00–12:00")).to_be_visible()

    # A valid booking: the area confirms it.
    form.fill(patient=first, doctor=DOCTOR, day=monday, start="09:00", reason="Follow-up visit")
    form.book()
    appointments.wait_for("booked")
    expect(appointments.confirmation).to_have_text(
        f"Appointment booked: {first} with Dr Synthetic Edit on Monday, "
        f"{monday.isoformat()}, from 09:00 to 09:30."
    )

    # Another patient in the same slot of the same doctor: refused, and the conflict explained.
    appointments.book_link.click()
    form.fill(patient=second, doctor=DOCTOR, day=monday, start="09:00", reason="First visit")
    form.book()
    expect(page).to_have_title(re.compile(r"^Error: Book an appointment"))
    expect(form.error_summary).to_contain_text(MESSAGES["slot_taken"])
    expect(page.locator("#start_time-error")).to_have_text(MESSAGES["slot_taken"])
    expect(form.start_time).to_be_focused()
    expect(form.reason).to_have_value("First visit")  # kept

    # The last slot of the morning is free: the corrected booking succeeds.
    form.fill(start="11:30").book()
    appointments.wait_for("booked")
    expect(appointments.confirmation).to_contain_text(f"{second} with Dr Synthetic Edit")
    assert sorted(stored(db_engine, booked_appointments)) == [
        (monday, "09:00", AppointmentStatus.SCHEDULED),
        (monday, "11:30", AppointmentStatus.SCHEDULED),
    ]


def test_doctors_cannot_book_appointments(signed_in):
    page = signed_in(Role.DOCTOR)

    page.get_by_role("navigation", name="Main").get_by_role("link", name="Appointments").click()
    expect(page.get_by_role("link", name="Book an appointment")).to_have_count(0)
    response = page.goto("/appointments/new")

    assert response.status == 403
    expect(page.get_by_role("heading", level=1)).to_have_text("Access denied")
    expect(page.get_by_role("button", name="Book appointment")).to_have_count(0)
