"""End-to-end test of US-18 in a browser: a doctor records a consultation, opens the medical
records area, downloads the CSV export and the file holds only their own consultation, with the
formula value neutralised (T-18.4). Receptionists, administrators and a browser without a session
are refused. Synthetic data only; the ``two_doctors`` fixture deletes the medical records,
appointments, profiles and accounts, and ``patient_name`` the patients."""

import csv
import io
from datetime import time, timedelta

import pytest
from playwright.sync_api import Browser, Page, expect
from sqlalchemy.orm import Session

from app.appointments import hospital_now
from app.export import COLUMNS
from app.models import Appointment, AppointmentStatus, MedicalRecord, Patient, Role
from tests.e2e.browser import log_in

pytestmark = pytest.mark.e2e

DIAGNOSIS = "=1+1 synthetic, to check the neutralisation"
NOTES = 'Synthetic notes: pain "7/10", left side.\nReturn in two weeks.'


@pytest.fixture
def consultations(two_doctors, db_engine) -> dict:
    """Ana, with a phone number, has a scheduled appointment with the first doctor yesterday at
    11:00, still to be recorded in the browser, and a consultation already recorded by the
    second doctor the day before."""
    ana = two_doctors["patient_ids"][0]
    first, second = two_doctors["doctor_ids"]
    yesterday = hospital_now().date() - timedelta(days=1)
    with Session(db_engine) as session:
        session.get(Patient, ana).phone = "+351 912 345 678"
        own = Appointment(
            doctor_id=first,
            patient_id=ana,
            appointment_date=yesterday,
            start_time=time(11),
            reason="Follow-up visit, after the tests",
        )
        others = Appointment(
            doctor_id=second,
            patient_id=ana,
            appointment_date=yesterday - timedelta(days=1),
            start_time=time(9),
            reason="Second opinion",
            status=AppointmentStatus.COMPLETED,
        )
        session.add_all([own, others])
        session.flush()
        session.add(
            MedicalRecord(
                appointment_id=others.id,
                patient_id=ana,
                doctor_id=second,
                visit_date=others.appointment_date,
                diagnosis="Recorded by the second doctor",
                notes="Not the first doctor's work.",
            )
        )
        session.commit()
        return {"appointment": own.id, "day": yesterday}


def record_the_consultation(page: Page, name: str, day: str) -> None:
    page.get_by_role("navigation", name="Main").get_by_role("link", name="Appointments").click()
    page.get_by_role("link", name=f"Record consultation for {name}, {day} 11:00").click()
    page.get_by_label("Diagnosis").fill(DIAGNOSIS)
    page.get_by_label("Notes").fill(NOTES)
    page.get_by_role("button", name="Complete consultation").click()
    expect(page.get_by_role("status").first).to_contain_text("Consultation recorded")


@pytest.mark.ui_smoke
def test_a_doctor_downloads_a_csv_with_only_their_own_consultation(
    page: Page, two_doctors, consultations
):
    first, _ = two_doctors["accounts"]
    ana = f"{two_doctors['patients']} Ana"
    day = consultations["day"].isoformat()
    log_in(page, first)
    record_the_consultation(page, ana, day)

    page.get_by_role("navigation", name="Main").get_by_role("link", name="Medical records").click()
    expect(page.get_by_role("heading", level=1)).to_have_text("Medical records")
    # The first doctor also has a completed appointment with Bruno, without a medical record.
    expect(page.get_by_test_id("consultation-count")).to_have_text(
        "You have recorded 1 consultation."
    )
    with page.expect_download() as started:
        page.get_by_role("link", name="Download my consultations (CSV)").click()
    download = started.value

    assert download.suggested_filename == f"consultations-{hospital_now().date()}.csv"
    content = download.path().read_bytes()
    assert content.startswith(b"\xef\xbb\xbf")  # the byte order mark for spreadsheets
    text = content.decode("utf-8-sig")
    assert text.splitlines()[0] == ",".join(COLUMNS)
    (row,) = csv.DictReader(io.StringIO(text))
    assert row["patient_name"] == ana
    assert row["visit_date"] == row["appointment_date"] == day
    assert row["appointment_time"] == "11:00"
    assert row["reason"] == "Follow-up visit, after the tests"
    assert row["diagnosis"] == "'" + DIAGNOSIS  # neutralised: a spreadsheet shows it as text
    # Browsers submit the line breaks of a text area as CRLF (HTML form submission), and the
    # export keeps the saved notes as they are, inside one quoted cell.
    assert row["notes"] == NOTES.replace("\n", "\r\n")
    assert "Recorded by the second doctor" not in text  # the second doctor's record of Ana
    assert "912 345 678" not in text  # no contact details


@pytest.mark.parametrize("role", [Role.RECEPTIONIST, Role.ADMINISTRATOR], ids=str)
def test_other_roles_have_no_export_and_are_refused_it(
    signed_in, browser: Browser, base_url, two_doctors, consultations, role
):
    page = signed_in(role)

    expect(page.get_by_role("navigation", name="Main")).not_to_contain_text("Medical records")
    response = page.goto("/records")
    assert response.status == 403
    expect(page.get_by_role("heading", level=1)).to_have_text("Access denied")
    expect(page.get_by_role("link", name="Download my consultations (CSV)")).to_have_count(0)
    refused = page.request.get("/records/export.csv")
    assert refused.status == 403
    assert "Second opinion" not in refused.text()
    assert "attachment" not in refused.headers.get("content-disposition", "")

    # A browser without a session is asked to log in, and receives no file.
    anonymous = browser.new_context(base_url=base_url)
    try:
        response = anonymous.request.get("/records/export.csv")
        assert response.status == 401
        assert "Second opinion" not in response.text()
    finally:
        anonymous.close()
