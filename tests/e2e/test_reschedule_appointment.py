"""End-to-end test of US-11 in a browser: a receptionist reschedules an appointment from the
appointment list, is refused a slot held by another appointment, with the reason and what was
typed kept, then moves it to a free slot and corrects its reason without moving it; doctors
cannot change appointments (T-11.4). Synthetic data only; the fixtures delete the appointments,
the patients, the doctor profile and its account."""

import re
from datetime import date, timedelta
from datetime import time as clock

import pytest
from playwright.sync_api import Page, expect
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.appointments import MESSAGES
from app.models import Appointment, AppointmentStatus, Patient, Role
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
    page.wait_for_url(re.compile(r"/appointments\?booked=\d+$"))


def stored(db_engine, patient_name: str) -> list[tuple]:
    """The appointments of the patient, as the database holds them."""
    with Session(db_engine) as session:
        rows = session.execute(
            select(Appointment.start_time, Appointment.reason, Appointment.status)
            .join(Patient)
            .where(Patient.full_name == patient_name)
        )
        return [tuple(row) for row in rows]


def test_reschedule_an_appointment_and_refuse_a_conflicting_slot(
    page: Page, e2e_accounts, patient_name, booked_appointments, db_engine
):
    monday = next_monday()
    log_in(page, e2e_accounts[Role.RECEPTIONIST])
    ana_name, bruno_name = f"{patient_name} Ana", f"{patient_name} Bruno"
    ana = f"{ana_name} ({register_patient(page, ana_name)})"
    bruno = f"{bruno_name} ({register_patient(page, bruno_name)})"
    book(page, ana, monday, "09:00", "Follow-up visit")
    book(page, bruno, monday, "10:00", "First visit")

    # The receptionist opens the form from the list: it is filled in as the appointment is.
    page.get_by_role("navigation", name="Main").get_by_role("link", name="Appointments").click()
    page.get_by_role(
        "link", name=f"Change the appointment of {ana_name}, {monday.isoformat()} 09:00"
    ).click()
    expect(page.get_by_role("heading", level=1)).to_have_text("Change an appointment")
    expect(page.get_by_label("Doctor")).to_have_value(str(booked_appointments))
    expect(page.get_by_label("Date")).to_have_value(monday.isoformat())
    expect(page.get_by_label("Start time")).to_have_value("09:00")
    expect(page.get_by_label("Reason")).to_have_value("Follow-up visit")

    # Bruno holds 10:00: the change is refused with the reason, and what was typed is kept.
    page.get_by_label("Start time").fill("10:00")
    page.get_by_label("Reason").fill("Moved at the patient's request")
    page.get_by_role("button", name="Save changes").click()
    expect(page).to_have_title(re.compile(r"^Error: Change an appointment"))
    expect(page.get_by_role("alert")).to_contain_text(MESSAGES["slot_taken"])
    expect(page.get_by_label("Start time")).to_have_value("10:00")
    expect(page.get_by_label("Start time")).to_be_focused()
    assert stored(db_engine, ana_name) == [
        (clock(9), "Follow-up visit", AppointmentStatus.SCHEDULED)
    ]

    # A free slot is saved: the list confirms it and highlights the row.
    page.get_by_label("Start time").fill("11:00")
    page.get_by_role("button", name="Save changes").click()
    page.wait_for_url(re.compile(r"/appointments\?updated=\d+$"))
    expect(page.get_by_role("status")).to_contain_text(
        f"Appointment changed: {ana} with Dr Synthetic Edit on Monday, {monday.isoformat()}, "
        "from 11:00 to 11:30. Reason: Moved at the patient's request"
    )
    expect(page.locator("tr.highlight")).to_contain_text(ana_name)
    expect(page.locator("tr.highlight")).to_contain_text("11:00–11:30")
    assert stored(db_engine, ana_name) == [
        (clock(11), "Moved at the patient's request", AppointmentStatus.SCHEDULED)
    ]

    # The 09:00 slot is free again; saving without moving the appointment does not conflict
    # with itself.
    page.get_by_role(
        "link", name=f"Change the appointment of {ana_name}, {monday.isoformat()} 11:00"
    ).click()
    page.get_by_label("Reason").fill("Follow-up visit, moved")
    page.get_by_role("button", name="Save changes").click()
    page.wait_for_url(re.compile(r"/appointments\?updated=\d+$"))
    assert stored(db_engine, ana_name) == [
        (clock(11), "Follow-up visit, moved", AppointmentStatus.SCHEDULED)
    ]
    assert stored(db_engine, bruno_name) == [
        (clock(10), "First visit", AppointmentStatus.SCHEDULED)
    ]


def test_doctors_cannot_change_appointments(
    page: Page, e2e_accounts, unlinked_doctor_account, patient_name, booked_appointments, db_engine
):
    name = f"{patient_name} Carla"
    with Session(db_engine) as session:
        patient = Patient(full_name=name, date_of_birth=date(1990, 5, 17))
        appointment = Appointment(
            patient=patient,
            doctor_id=booked_appointments,
            appointment_date=next_monday(),
            start_time=clock(9),
            reason="Synthetic follow-up",
        )
        session.add(appointment)
        session.commit()
        appointment_id = appointment.id
    log_in(page, unlinked_doctor_account)  # the doctor of the appointment

    page.get_by_role("navigation", name="Main").get_by_role("link", name="Appointments").click()
    expect(page.get_by_role("row").filter(has_text=name)).to_be_visible()
    expect(page.get_by_role("link", name=re.compile(r"^Change the appointment"))).to_have_count(0)
    response = page.goto(f"/appointments/{appointment_id}/edit")

    assert response.status == 403
    expect(page.get_by_role("heading", level=1)).to_have_text("Access denied")
    expect(page.get_by_role("button", name="Save changes")).to_have_count(0)
    assert stored(db_engine, name) == [
        (clock(9), "Synthetic follow-up", AppointmentStatus.SCHEDULED)
    ]
