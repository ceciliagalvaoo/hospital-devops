"""End-to-end test of US-07 in a browser: a doctor records the consultation of a scheduled
appointment from their appointment list and sees it completed, and the consultation cannot be
recorded twice or by another doctor (T-07.5). Synthetic data only; the ``two_doctors`` fixture
deletes the medical records, appointments, profiles and accounts."""

from datetime import date, time, timedelta

import pytest
from playwright.sync_api import Page, expect
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.appointments import hospital_now
from app.models import Appointment, AppointmentStatus, MedicalRecord
from tests.e2e.browser import log_in

pytestmark = pytest.mark.e2e


@pytest.fixture
def yesterdays_appointment(two_doctors, db_engine) -> int:
    """A scheduled appointment of the first doctor with Ana, yesterday at 11:00."""
    ana = two_doctors["patient_ids"][0]
    with Session(db_engine) as session:
        appointment = Appointment(
            doctor_id=two_doctors["doctor_ids"][0],
            patient_id=ana,
            appointment_date=hospital_now().date() - timedelta(days=1),
            start_time=time(11),
            reason="Follow-up visit",
        )
        session.add(appointment)
        session.commit()
        return appointment.id


@pytest.mark.ui_smoke
def test_a_doctor_records_a_consultation_and_sees_it_completed(
    page: Page, two_doctors, yesterdays_appointment, db_engine
):
    first, _ = two_doctors["accounts"]
    name = two_doctors["patients"]
    day = (hospital_now().date() - timedelta(days=1)).isoformat()
    log_in(page, first)

    page.get_by_role("navigation", name="Main").get_by_role("link", name="Appointments").click()
    record = page.get_by_role("link", name=f"Record consultation for {name} Ana, {day} 11:00")
    expect(page.get_by_role("link", name="Record consultation")).to_have_count(1)  # only past ones
    record.click()

    expect(page.get_by_role("heading", level=1)).to_have_text("Record the consultation")
    expect(page.locator("dl")).to_contain_text(f"{name} Ana")
    expect(page.get_by_label("Visit date")).to_have_value(day)
    page.get_by_label("Notes").fill("Synthetic notes: headache for two weeks, examination normal.")
    page.get_by_role("button", name="Complete consultation").click()

    expect(page.get_by_role("alert")).to_contain_text("Enter the diagnosis.")
    expect(page.get_by_label("Diagnosis")).to_be_focused()
    expect(page.get_by_label("Notes")).to_have_value(
        "Synthetic notes: headache for two weeks, examination normal."
    )
    page.get_by_label("Diagnosis").fill("Synthetic tension-type headache")
    page.get_by_role("button", name="Complete consultation").click()

    page.wait_for_url(f"**/appointments?completed={yesterdays_appointment}")
    expect(page.get_by_role("status").first).to_have_text(
        f"Consultation recorded: {name} Ana ({_record_number(page)}) on "
        f"{_weekday(day)}, {day}. The appointment is completed."
    )
    row = page.locator("tr.highlight")
    expect(row).to_contain_text(f"{day} 11:00–11:30")
    expect(row.get_by_role("cell").last).to_have_text("Completed")
    expect(page.get_by_role("link", name="Record consultation")).to_have_count(0)

    api = page.request.get(f"/api/appointments/{yesterdays_appointment}").json()
    assert api["status"] == "completed"
    with Session(db_engine) as session:
        saved = session.scalars(
            select(MedicalRecord).where(MedicalRecord.appointment_id == yesterdays_appointment)
        ).one()
        assert (saved.visit_date.isoformat(), saved.diagnosis) == (
            day,
            "Synthetic tension-type headache",
        )
        status = session.get(Appointment, yesterdays_appointment).status
    assert status is AppointmentStatus.COMPLETED

    # Opening the form again, for example from the browser history, explains why it is closed.
    response = page.goto(f"/appointments/{yesterdays_appointment}/consultation")
    assert response.status == 409
    expect(page.get_by_role("heading", level=1)).to_have_text("Consultation already recorded")


def test_another_doctor_cannot_record_the_consultation(
    page: Page, two_doctors, yesterdays_appointment
):
    _, second = two_doctors["accounts"]
    log_in(page, second)

    response = page.goto(f"/appointments/{yesterdays_appointment}/consultation")

    assert response.status == 403
    expect(page.get_by_role("heading", level=1)).to_have_text("Access denied")
    expect(page.get_by_role("alert")).to_have_text(
        "You can record consultations only for your own appointments."
    )


def _record_number(page: Page) -> str:
    return page.locator("tr.highlight td").nth(2).inner_text().split("(")[-1].rstrip(")")


def _weekday(day: str) -> str:
    return date.fromisoformat(day).strftime("%A")
