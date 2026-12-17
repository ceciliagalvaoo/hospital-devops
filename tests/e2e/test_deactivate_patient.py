"""End-to-end test of US-17 in a browser: deactivate a patient (T-17.5). A receptionist
registers a patient who then has a scheduled appointment, and deactivates the record; the record
and the appointment are kept, the doctor still opens the record, and the patient can no longer
be booked. Two browser contexts are used, one for the reception and one for the doctor.
Synthetic data only; the fixtures delete the appointment, the patient, the doctor profile and
its account."""

import re
from datetime import date, timedelta
from datetime import time as clock

import pytest
from playwright.sync_api import Browser, Page, expect
from sqlalchemy import select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app.models import Appointment, AppointmentStatus, Patient, Role
from tests.e2e.browser import log_in, register_patient

pytestmark = pytest.mark.e2e


def next_monday() -> date:
    """A Monday at least two days ahead, so it has not passed in the hospital's time zone."""
    today = date.today()
    days_ahead = (7 - today.weekday()) % 7
    if days_ahead < 2:
        days_ahead += 7
    return today + timedelta(days=days_ahead)


def patient_id(db_engine: Engine, name: str) -> int:
    with Session(db_engine) as session:
        return session.scalar(select(Patient.id).where(Patient.full_name == name))


def state(db_engine: Engine, patient: int) -> tuple[bool, list[AppointmentStatus]]:
    """Whether the patient is active, and the status of each of their appointments."""
    with Session(db_engine) as session:
        active = session.get(Patient, patient).is_active
        statuses = session.scalars(
            select(Appointment.status).where(Appointment.patient_id == patient)
        ).all()
        return active, list(statuses)


def test_deactivate_a_patient_and_new_bookings_are_refused(
    page: Page,
    browser: Browser,
    base_url,
    e2e_accounts,
    unlinked_doctor_account,
    booked_appointments,
    patient_name,
    db_engine,
):
    name = f"{patient_name} Ana"
    log_in(page, e2e_accounts[Role.RECEPTIONIST])
    record_number = register_patient(page, name)
    patient = patient_id(db_engine, name)
    with Session(db_engine) as session:
        session.add(
            Appointment(
                patient_id=patient,
                doctor_id=booked_appointments,  # Dr Synthetic Edit, Monday 08:00-12:00
                appointment_date=next_monday(),
                start_time=clock(9),
                reason="Synthetic follow-up",
            )
        )
        session.commit()
    assert state(db_engine, patient) == (True, [AppointmentStatus.SCHEDULED])

    # The receptionist finds the patient and opens the confirmation from the record.
    page.get_by_role("navigation", name="Main").get_by_role("link", name="Patients").click()
    page.get_by_label("Search by name or record number").fill(record_number)
    page.get_by_role("button", name="Search").click()
    page.get_by_role("link", name=name, exact=True).click()
    page.get_by_role("link", name="Deactivate patient").click()
    expect(page.get_by_role("heading", level=1)).to_have_text(f"Deactivate {name}")
    expect(page.get_by_test_id("scheduled-appointments")).to_contain_text(
        f"{name} has 1 scheduled appointment from today. It stays booked"
    )

    # Cancelling returns to the record, which is still active.
    page.get_by_role("link", name="Cancel").click()
    expect(page).to_have_url(re.compile(rf"/patients/{patient}$"))
    expect(page.get_by_role("heading", level=1)).to_have_text(name)
    assert state(db_engine, patient) == (True, [AppointmentStatus.SCHEDULED])

    # Confirmed: the record is inactive, its details and the appointment are kept.
    page.get_by_role("link", name="Deactivate patient").click()
    page.get_by_role("button", name="Deactivate patient").click()
    page.wait_for_url(re.compile(rf"/patients/{patient}\?deactivated=1$"))
    expect(page.get_by_role("status")).to_have_text(
        f"The record of {name} was deactivated. New appointments for them are refused; "
        "the appointments already booked are kept."
    )
    expect(page.get_by_role("heading", level=1)).to_have_text(f"{name} Inactive")
    expect(page.get_by_test_id("record-number")).to_have_text(record_number)
    expect(page.get_by_role("link", name="Deactivate patient")).to_have_count(0)
    assert state(db_engine, patient) == (False, [AppointmentStatus.SCHEDULED])

    # The search still finds the record, marked inactive.
    page.goto(f"/patients?q={record_number}")
    expect(page.get_by_role("row").filter(has_text=record_number)).to_contain_text("Inactive")

    # The appointment is still listed, scheduled, with the patient marked inactive...
    page.get_by_role("navigation", name="Main").get_by_role("link", name="Appointments").click()
    booked = page.get_by_role("row").filter(has_text=name)
    expect(booked).to_contain_text(f"({record_number}) Inactive")
    expect(booked).to_contain_text("Scheduled")

    # ...but the patient can no longer be booked: the form does not offer them.
    page.get_by_role("link", name="Book an appointment").click()
    expect(page.get_by_label("Patient").locator("option").filter(has_text=name)).to_have_count(0)

    # The doctor still sees the appointment and opens the record, marked inactive.
    doctor = browser.new_context(base_url=base_url).new_page()
    log_in(doctor, unlinked_doctor_account)
    doctor.get_by_role("navigation", name="Main").get_by_role("link", name="Appointments").click()
    doctor.get_by_role("link", name=name, exact=True).click()
    expect(doctor).to_have_url(re.compile(rf"/records/patients/{patient}$"))
    expect(doctor.get_by_role("heading", level=1)).to_have_text(f"{name} Inactive")
    doctor.context.close()
    assert state(db_engine, patient) == (False, [AppointmentStatus.SCHEDULED])


def test_doctors_cannot_deactivate_patients(page: Page, e2e_accounts, patient_name, db_engine):
    name = f"{patient_name} Bruno"
    with Session(db_engine) as session:
        session.add(Patient(full_name=name, date_of_birth=date(1990, 5, 17)))
        session.commit()
    patient = patient_id(db_engine, name)
    log_in(page, e2e_accounts[Role.DOCTOR])

    expect(
        page.get_by_role("navigation", name="Main").get_by_role("link", name="Patients")
    ).to_have_count(0)
    response = page.goto(f"/patients/{patient}/deactivate")

    assert response.status == 403
    expect(page.get_by_role("heading", level=1)).to_have_text("Access denied")
    expect(page.get_by_role("button", name="Deactivate patient")).to_have_count(0)
    assert state(db_engine, patient) == (True, [])
