"""End-to-end test of US-16 in a browser: deactivate a doctor (T-16.5). An administrator
deactivates a doctor who has a scheduled appointment; the profile and the appointment are kept,
and the reception can no longer book the doctor. Two browser contexts are used, one for the
administrator and one for the reception. Synthetic data only; the fixtures delete the
appointment, the patient, the doctor profile and its account."""

import re
from datetime import date, timedelta
from datetime import time as clock

import pytest
from playwright.sync_api import Browser, Page, expect
from sqlalchemy import select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.models import Appointment, AppointmentStatus, Doctor, Patient, Role
from tests.e2e.browser import log_in

pytestmark = pytest.mark.e2e

NAME = "Dr Synthetic Edit"  # the doctor_profile fixture: Monday 08:00-12:00


def next_monday() -> date:
    """A Monday at least two days ahead, so it has not passed in the hospital's time zone."""
    today = date.today()
    days_ahead = (7 - today.weekday()) % 7
    if days_ahead < 2:
        days_ahead += 7
    return today + timedelta(days=days_ahead)


def state(db_engine: Engine, doctor_id: int) -> tuple[bool, list[AppointmentStatus]]:
    """Whether the doctor is active, and the status of each of their appointments."""
    with Session(db_engine) as session:
        doctor = session.get(Doctor, doctor_id)
        statuses = session.scalars(
            select(Appointment.status).where(Appointment.doctor_id == doctor_id)
        ).all()
        return doctor.is_active, list(statuses)


@pytest.fixture
def scheduled_appointment(db_engine: Engine, booked_appointments: int, patient_name: str) -> str:
    """A scheduled appointment of the doctor next Monday at 09:00; return the patient's name.
    ``booked_appointments`` deletes it, ``patient_name`` the patient."""
    name = f"{patient_name} Ana"
    with Session(db_engine) as session:
        session.add(
            Appointment(
                patient=Patient(full_name=name, date_of_birth=date(1990, 5, 17)),
                doctor_id=booked_appointments,
                appointment_date=next_monday(),
                start_time=clock(9),
                reason="Synthetic follow-up",
            )
        )
        session.commit()
    return name


def test_deactivate_a_doctor_and_new_bookings_are_refused(
    page: Page,
    browser: Browser,
    base_url,
    e2e_accounts,
    booked_appointments,
    scheduled_appointment,
    db_engine,
):
    doctor_id = booked_appointments
    assert state(db_engine, doctor_id) == (True, [AppointmentStatus.SCHEDULED])

    # The administrator finds the doctor in the list and opens the confirmation.
    log_in(page, e2e_accounts[Role.ADMINISTRATOR])
    page.get_by_role("navigation", name="Main").get_by_role("link", name="Doctors").click()
    row = page.get_by_role("row", name=re.compile(rf"^{NAME} "))
    expect(row).to_contain_text("Active")
    row.get_by_role("link", name=f"Deactivate {NAME}").click()
    expect(page.get_by_role("heading", level=1)).to_have_text(f"Deactivate {NAME}")
    expect(page.get_by_test_id("scheduled-appointments")).to_contain_text(
        f"{NAME} has 1 scheduled appointment from today. It stays booked"
    )

    # Cancelling returns to the profile, which is still active.
    page.get_by_role("link", name="Cancel").click()
    expect(page).to_have_url(re.compile(rf"/doctors/{doctor_id}$"))
    expect(page.get_by_role("heading", level=1)).to_have_text(NAME)
    assert state(db_engine, doctor_id) == (True, [AppointmentStatus.SCHEDULED])

    # Confirmed from the profile: the doctor is inactive, and the appointment is kept.
    page.get_by_role("link", name="Deactivate doctor").click()
    page.get_by_role("button", name="Deactivate doctor").click()
    page.wait_for_url(re.compile(rf"/doctors/{doctor_id}\?deactivated=1$"))
    expect(page.get_by_role("status")).to_have_text(
        f"{NAME} deactivated. New appointments with them are refused; "
        "the appointments already booked are kept."
    )
    expect(page.get_by_role("heading", level=1)).to_have_text(f"{NAME} Inactive")
    expect(page.get_by_text("Monday")).to_be_visible()  # the availability is kept
    expect(page.get_by_role("link", name="Deactivate doctor")).to_have_count(0)
    assert state(db_engine, doctor_id) == (False, [AppointmentStatus.SCHEDULED])

    page.get_by_role("link", name="Back to doctors").click()
    row = page.get_by_role("row", name=re.compile(rf"^{NAME} "))
    expect(row).to_contain_text("Inactive")
    expect(row.get_by_role("link", name=f"Deactivate {NAME}")).to_have_count(0)

    # The reception still sees the booked appointment, with the doctor marked inactive...
    reception = browser.new_context(base_url=base_url).new_page()
    log_in(reception, e2e_accounts[Role.RECEPTIONIST])
    reception.get_by_role("navigation", name="Main").get_by_role(
        "link", name="Appointments"
    ).click()
    booked = reception.get_by_role("row").filter(has_text=scheduled_appointment)
    expect(booked).to_contain_text(f"{NAME} Inactive")
    expect(booked).to_contain_text("Scheduled")

    # ...but can no longer book the doctor: the form does not offer them.
    reception.get_by_role("link", name="Book an appointment").click()
    expect(reception).to_have_url(re.compile(r"/appointments/new$"))
    doctors = reception.get_by_label("Doctor").locator("option")
    expect(doctors.filter(has_text=NAME)).to_have_count(0)
    # Nor its weekly availability (the list is absent when no other doctor is active).
    expect(reception.get_by_text(f"{NAME}: Monday")).to_have_count(0)
    reception.context.close()
    assert state(db_engine, doctor_id) == (False, [AppointmentStatus.SCHEDULED])


@pytest.mark.parametrize("role", [Role.RECEPTIONIST, Role.DOCTOR], ids=str)
def test_receptionists_and_doctors_cannot_deactivate_doctors(
    page: Page, e2e_accounts, doctor_profile, db_engine, role
):
    log_in(page, e2e_accounts[role])

    expect(
        page.get_by_role("navigation", name="Main").get_by_role("link", name="Doctors")
    ).to_have_count(0)
    response = page.goto(f"/doctors/{doctor_profile}/deactivate")

    assert response.status == 403
    expect(page.get_by_role("heading", level=1)).to_have_text("Access denied")
    expect(page.get_by_role("button", name="Deactivate doctor")).to_have_count(0)
    assert state(db_engine, doctor_profile) == (True, [])
