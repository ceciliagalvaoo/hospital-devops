"""End-to-end test of US-08 in a browser: a doctor records a consultation and reads it in the
patient's medical history, another doctor of the same patient reads it with its author, and a
doctor without an appointment with the patient is refused (T-08.4). Synthetic data only; the
``two_doctors`` fixture deletes the medical records, appointments, profiles and accounts."""

from datetime import time, timedelta

import pytest
from playwright.sync_api import Page, expect
from sqlalchemy.orm import Session

from app.appointments import hospital_now
from app.models import Appointment
from tests.e2e.browser import log_in

pytestmark = pytest.mark.e2e

NOTES = "Headache for two weeks, worse in the evening.\nExamination normal."


@pytest.fixture
def ana(two_doctors, db_engine) -> dict:
    """Ana's appointments: yesterday with the first doctor, to be recorded, and an upcoming one
    with the second doctor, which authorises the second doctor to read her history."""
    ana_id = two_doctors["patient_ids"][0]
    first, second = two_doctors["doctor_ids"]
    yesterday = hospital_now().date() - timedelta(days=1)
    with Session(db_engine) as session:
        past = Appointment(
            doctor_id=first,
            patient_id=ana_id,
            appointment_date=yesterday,
            start_time=time(11),
            reason="Follow-up visit",
        )
        upcoming = Appointment(
            doctor_id=second,
            patient_id=ana_id,
            appointment_date=yesterday + timedelta(days=30),
            start_time=time(10),
            reason="Second opinion",
        )
        session.add_all([past, upcoming])
        session.commit()
        return {"id": ana_id, "appointment": past.id, "day": yesterday.isoformat()}


def test_a_consultation_is_recorded_and_read_in_the_history(page: Page, two_doctors, ana):
    first, second = two_doctors["accounts"]
    name = f"{two_doctors['patients']} Ana"
    log_in(page, first)

    # Before the consultation, the history of Ana is empty.
    page.get_by_role("navigation", name="Main").get_by_role("link", name="Appointments").click()
    page.get_by_role("link", name=name).first.click()
    page.get_by_role("link", name="Read the medical history").click()
    expect(page.get_by_role("heading", level=1)).to_have_text(f"Medical history of {name}")
    expect(page.get_by_role("status")).to_contain_text("No medical records yet.")

    # The doctor records the consultation from the appointment list.
    page.goto("/appointments")
    page.get_by_role("link", name=f"Record consultation for {name}, {ana['day']} 11:00").click()
    page.get_by_label("Diagnosis").fill("Synthetic tension-type headache")
    page.get_by_label("Notes").fill(NOTES)
    page.get_by_role("button", name="Complete consultation").click()
    page.wait_for_url(f"**/appointments?completed={ana['appointment']}")

    # The history now shows the consultation.
    page.goto(f"/records/patients/{ana['id']}/history")
    expect(page.get_by_role("status")).to_have_count(0)
    expect(page.get_by_text("1 consultation, from the oldest to the most recent")).to_be_visible()
    card = page.locator("ol.history > li")
    expect(card).to_have_count(1)
    expect(card.get_by_role("heading", level=2)).to_contain_text(ana["day"])
    expect(card).to_contain_text("Synthetic tension-type headache")
    expect(card.locator("dd.notes")).to_have_text(NOTES)
    expect(card).to_contain_text("Dr One Synthetic, Cardiology")

    # Another doctor with an appointment with Ana reads the same record, with its author.
    page.get_by_role("button", name="Log out").click()
    log_in(page, second)
    page.goto(f"/records/patients/{ana['id']}/history")
    expect(page.get_by_role("heading", level=1)).to_have_text(f"Medical history of {name}")
    expect(page.locator("ol.history > li")).to_contain_text("Dr One Synthetic, Cardiology")
    expect(page.locator("ol.history > li")).to_contain_text("Synthetic tension-type headache")


def test_a_doctor_without_an_appointment_with_the_patient_is_refused(page: Page, two_doctors):
    first, _ = two_doctors["accounts"]
    carla = two_doctors["patient_ids"][2]  # Carla has an appointment with the second doctor only
    log_in(page, first)

    response = page.goto(f"/records/patients/{carla}/history")

    assert response.status == 403
    expect(page.get_by_role("heading", level=1)).to_have_text("Access denied")
    expect(page.get_by_role("alert")).to_have_text(
        "You can open only the records of patients who have an appointment with you."
    )
