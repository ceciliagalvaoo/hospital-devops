"""End-to-end test of US-12 in a browser: a receptionist cancels an appointment after its
confirmation, sees it kept as cancelled with who cancelled it, and books another patient in the
released slot; doctors cannot cancel (T-12.4). Synthetic data only; the fixtures delete the
appointments, the patients, the doctor profile and its account."""

import re
from datetime import date, timedelta

import pytest
from playwright.sync_api import Page, expect
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Appointment, AppointmentStatus, Role, StaffAccount
from tests.e2e.browser import log_in, register_patient

pytestmark = pytest.mark.e2e

DOCTOR = "Dr Synthetic Edit (Cardiology)"  # the doctor_profile fixture: Monday 08:00-12:00


def next_monday() -> date:
    """A Monday at least two days ahead, so it has not passed in the hospital's time zone."""
    today = date.today()
    days_ahead = (7 - today.weekday()) % 7
    if days_ahead < 2:
        days_ahead += 7
    return today + timedelta(days=days_ahead)


def book(page: Page, patient: str, day: date, start: str, reason: str) -> None:
    page.goto("/appointments/new")
    page.get_by_label("Patient").select_option(label=patient)
    page.get_by_label("Doctor").select_option(label=DOCTOR)
    page.get_by_label("Date").fill(day.isoformat())
    page.get_by_label("Start time").fill(start)
    page.get_by_label("Reason").fill(reason)
    page.get_by_role("button", name="Book appointment").click()


def test_cancel_an_appointment_and_book_the_released_slot(
    page: Page, e2e_accounts, patient_name, booked_appointments, db_engine
):
    monday = next_monday()
    receptionist = e2e_accounts[Role.RECEPTIONIST]
    log_in(page, receptionist)
    ana_name, bruno_name = f"{patient_name} Ana", f"{patient_name} Bruno"
    ana = f"{ana_name} ({register_patient(page, ana_name)})"
    bruno = f"{bruno_name} ({register_patient(page, bruno_name)})"
    book(page, ana, monday, "09:00", "Follow-up visit")
    page.wait_for_url(re.compile(r"/appointments\?booked=\d+$"))

    # The slot is taken while Ana's appointment is scheduled.
    book(page, bruno, monday, "09:00", "First visit")
    expect(page).to_have_title(re.compile(r"^Error: Book an appointment"))

    # The confirmation describes the appointment; keeping it changes nothing.
    page.goto("/appointments")
    cancel = page.get_by_role(
        "link", name=f"Cancel the appointment of {ana_name}, {monday.isoformat()} 09:00"
    )
    cancel.click()
    expect(page.get_by_role("heading", level=1)).to_have_text("Cancel an appointment")
    expect(page.locator("dl")).to_contain_text(ana)
    expect(page.locator("dl")).to_contain_text(f"Monday, {monday.isoformat()}, 09:00–09:30")
    page.get_by_role("link", name="Keep the appointment").click()
    expect(page).to_have_url(re.compile(r"/appointments$"))
    expect(cancel).to_be_visible()

    # Cancelling keeps the appointment as cancelled, with who cancelled it.
    cancel.click()
    page.get_by_role("button", name="Cancel appointment").click()
    page.wait_for_url(re.compile(r"/appointments\?cancelled=\d+$"))
    expect(page.get_by_role("status")).to_have_text(
        f"Appointment cancelled: {ana} with Dr Synthetic Edit on Monday, {monday.isoformat()}, "
        "from 09:00 to 09:30. The slot can be booked again."
    )
    row = page.locator("tr.highlight")
    expect(row).to_contain_text(ana_name)
    expect(row.get_by_role("cell").last).to_contain_text(f"Cancelled by {receptionist.login}")
    expect(row.get_by_role("link", name=re.compile("^Cancel"))).to_have_count(0)

    # The released slot is booked for Bruno.
    book(page, bruno, monday, "09:00", "First visit")
    page.wait_for_url(re.compile(r"/appointments\?booked=\d+$"))
    expect(page.get_by_role("status")).to_contain_text(f"Appointment booked: {bruno}")

    with Session(db_engine) as session:
        rows = session.scalars(
            select(Appointment)
            .where(Appointment.doctor_id == booked_appointments)
            .order_by(Appointment.id)
        ).all()
        stored = [
            (a.patient.full_name, a.start_time.strftime("%H:%M"), a.status, a.cancelled_by_id)
            for a in rows
        ]
        staff_id = session.scalar(
            select(StaffAccount.id).where(StaffAccount.login == receptionist.login)
        )
    assert stored == [
        (ana_name, "09:00", AppointmentStatus.CANCELLED, staff_id),
        (bruno_name, "09:00", AppointmentStatus.SCHEDULED, None),
    ]


def test_doctors_cannot_cancel_appointments(page: Page, two_doctors):
    # The first doctor has a scheduled appointment with Ana (the two_doctors fixture).
    first, _ = two_doctors["accounts"]
    scheduled = two_doctors["appointments"][0]
    log_in(page, first)

    page.get_by_role("navigation", name="Main").get_by_role("link", name="Appointments").click()
    expect(page.get_by_role("cell", name="Scheduled")).to_have_count(1)
    expect(page.get_by_role("link", name=re.compile("^Cancel"))).to_have_count(0)
    response = page.goto(f"/appointments/{scheduled}/cancel")

    assert response.status == 403
    expect(page.get_by_role("heading", level=1)).to_have_text("Access denied")
    expect(page.get_by_role("button", name="Cancel appointment")).to_have_count(0)
