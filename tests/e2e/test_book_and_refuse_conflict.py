"""End-to-end test of US-04 in a browser: book an appointment and see a conflicting booking
refused (T-04.6). Synthetic data only; the fixtures delete the appointments, the patient, the
doctor profile and its account."""

import re
from datetime import date, timedelta

import pytest
from playwright.sync_api import Page, expect
from sqlalchemy import select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.appointments import MESSAGES
from app.models import Appointment, AppointmentStatus, Role
from tests.e2e.browser import log_in, register_patient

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


def fill_booking(page: Page, patient: str, day: date, start: str, reason: str) -> None:
    page.get_by_label("Patient").select_option(label=patient)
    page.get_by_label("Doctor").select_option(label=DOCTOR)
    page.get_by_label("Date").fill(day.isoformat())
    page.get_by_label("Start time").fill(start)
    page.get_by_label("Reason").fill(reason)
    page.get_by_role("button", name="Book appointment").click()


def test_book_an_appointment_and_refuse_a_conflicting_booking(
    page: Page, e2e_accounts, patient_name, booked_appointments, db_engine
):
    monday = next_monday()
    log_in(page, e2e_accounts[Role.RECEPTIONIST])
    first_name, second_name = f"{patient_name} Ana", f"{patient_name} Bruno"
    first = f"{first_name} ({register_patient(page, first_name)})"
    second = f"{second_name} ({register_patient(page, second_name)})"

    # From the navigation to the form, which offers the new patients and the doctor.
    page.get_by_role("navigation", name="Main").get_by_role("link", name="Appointments").click()
    page.get_by_role("link", name="Book an appointment").click()
    expect(page).to_have_url(re.compile(r"/appointments/new$"))
    page.get_by_text("Weekly availability of the doctors").click()
    expect(page.get_by_text("Dr Synthetic Edit: Monday 08:00–12:00")).to_be_visible()

    # A valid booking: the area confirms it.
    fill_booking(page, first, monday, "09:00", "Follow-up visit")
    page.wait_for_url(re.compile(r"/appointments\?booked=\d+$"))
    expect(page.get_by_role("status")).to_have_text(
        f"Appointment booked: {first} with Dr Synthetic Edit on Monday, "
        f"{monday.isoformat()}, from 09:00 to 09:30."
    )

    # Another patient in the same slot of the same doctor: refused, and the conflict explained.
    page.get_by_role("link", name="Book an appointment").click()
    fill_booking(page, second, monday, "09:00", "First visit")
    expect(page).to_have_title(re.compile(r"^Error: Book an appointment"))
    expect(page.get_by_role("alert")).to_contain_text(MESSAGES["slot_taken"])
    expect(page.locator("#start_time-error")).to_have_text(MESSAGES["slot_taken"])
    assert page.evaluate("document.activeElement.id") == "start_time"
    expect(page.get_by_label("Reason")).to_have_value("First visit")  # kept

    # The last slot of the morning is free: the corrected booking succeeds.
    page.get_by_label("Start time").fill("11:30")
    page.get_by_role("button", name="Book appointment").click()
    page.wait_for_url(re.compile(r"/appointments\?booked=\d+$"))
    expect(page.get_by_role("status")).to_contain_text(f"{second} with Dr Synthetic Edit")
    assert sorted(stored(db_engine, booked_appointments)) == [
        (monday, "09:00", AppointmentStatus.SCHEDULED),
        (monday, "11:30", AppointmentStatus.SCHEDULED),
    ]


def test_doctors_cannot_book_appointments(page: Page, e2e_accounts):
    log_in(page, e2e_accounts[Role.DOCTOR])

    page.get_by_role("navigation", name="Main").get_by_role("link", name="Appointments").click()
    expect(page.get_by_role("link", name="Book an appointment")).to_have_count(0)
    response = page.goto("/appointments/new")

    assert response.status == 403
    expect(page.get_by_role("heading", level=1)).to_have_text("Access denied")
    expect(page.get_by_role("button", name="Book appointment")).to_have_count(0)
