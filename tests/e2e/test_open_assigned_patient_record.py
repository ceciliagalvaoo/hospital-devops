"""End-to-end test of US-06 in a browser: a doctor opens an assigned patient's record from their
appointment list, and is refused the record of another doctor's patient and of a missing id
through direct requests (T-06.4). Synthetic data only; the ``two_doctors`` fixture deletes the
appointments, profiles and accounts."""

import re
from datetime import date, time

import pytest
from playwright.sync_api import Page, expect
from sqlalchemy.orm import Session

from app.models import Appointment
from app.routes.patients import NOT_YOUR_PATIENT
from tests.e2e.browser import log_in

pytestmark = pytest.mark.e2e

REFUSAL = "You can open only the records of patients who have an appointment with you."


def test_a_doctor_opens_an_assigned_patients_record_from_the_appointment_list(
    page: Page, two_doctors, db_engine
):
    first, _ = two_doctors["accounts"]
    name = two_doctors["patients"]
    _, bruno, _ = two_doctors["patient_ids"]
    with Session(db_engine) as session:  # Bruno also sees the second doctor (fixture cleanup)
        session.add(
            Appointment(
                doctor_id=two_doctors["doctor_ids"][1],
                patient_id=bruno,
                appointment_date=date(2027, 3, 4),
                start_time=time(11),
                reason="Another doctor's reason",
            )
        )
        session.commit()
    log_in(page, first)

    page.get_by_role("navigation", name="Main").get_by_role("link", name="Appointments").click()
    expect(page.get_by_role("link", name=f"{name} Carla")).to_have_count(0)  # not their patient
    page.get_by_role("link", name=f"{name} Bruno").click()

    expect(page.get_by_role("heading", level=1)).to_have_text(f"{name} Bruno")
    expect(page.get_by_test_id("record-number")).to_have_text(re.compile(r"^P-\d{6}$"))
    expect(page.locator("dl")).to_contain_text("1990-05-17")
    rows = [" ".join(row.split()) for row in page.locator("tbody tr").all_inner_texts()]
    assert rows == ["Tue 2027-03-02 10:00–10:30 Synthetic reason Completed"]  # only their own
    expect(page.get_by_role("link", name="Edit contact details")).to_have_count(0)

    page.get_by_role("link", name="Back to your appointments").click()
    expect(page.get_by_role("heading", level=1)).to_have_text("Appointments")


def test_a_doctor_is_refused_other_records_by_direct_request(page: Page, two_doctors):
    first, _ = two_doctors["accounts"]
    ana, _, carla = two_doctors["patient_ids"]
    log_in(page, first)

    # The doctor changes the id in the address: another doctor's patient, then a missing one.
    for patient_id in (carla, max(two_doctors["patient_ids"]) + 100000):
        response = page.goto(f"/records/patients/{patient_id}")
        assert response.status == 403
        expect(page.get_by_role("heading", level=1)).to_have_text("Access denied")
        expect(page.get_by_role("alert")).to_have_text(REFUSAL)
        api = page.request.get(f"/api/patients/{patient_id}")
        assert (api.status, api.json()) == (403, {"detail": NOT_YOUR_PATIENT})

    assert page.goto(f"/records/patients/{ana}").status == 200
