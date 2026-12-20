"""End-to-end check that the pages fit a 320 px wide screen without horizontal scrolling.

Reproduces #202: a long login in the home page heading made the page wider than the screen.
"""

from datetime import date, timedelta
from datetime import time as clock

import pytest
from playwright.sync_api import Page
from sqlalchemy.orm import Session

from app.models import Appointment, Patient, Role
from tests.e2e.browser import log_in

pytestmark = pytest.mark.e2e

SMALL_SCREEN = {"width": 320, "height": 640}
SCROLLS_HORIZONTALLY = "document.documentElement.scrollWidth > document.documentElement.clientWidth"
PAGES = [
    "/",
    "/patients",
    "/patients/new",
    "/doctors",
    "/appointments",
    "/records",
    "/staff",
    "/no-such-page",
]


def assert_fits(page: Page, description: str) -> None:
    assert not page.evaluate(SCROLLS_HORIZONTALLY), f"{description} scrolls horizontally"


@pytest.mark.parametrize("role", list(Role), ids=str)
def test_pages_fit_a_320_px_screen(page: Page, e2e_accounts, role):
    account = e2e_accounts[role]
    page.set_viewport_size(SMALL_SCREEN)

    page.goto("/login")
    assert_fits(page, "the login page")
    page.get_by_label("Login", exact=True).fill(account.login)
    page.get_by_label("Password", exact=True).fill("wrong-password")
    page.get_by_role("button", name="Log in").click()
    assert_fits(page, "the login error")
    page.get_by_label("Password", exact=True).fill(account.password)
    page.get_by_role("button", name="Log in").click()
    page.wait_for_url("**/")

    for path in PAGES:  # includes the areas of other roles and the not-found page
        page.goto(path)
        assert_fits(page, f"{path} for {role.value}")


def test_long_login_fits_a_320_px_screen(page: Page, e2e_long_login_account):
    # The longest login a staff account can have (64 characters) has no break opportunities.
    page.set_viewport_size(SMALL_SCREEN)
    page.goto("/login")
    page.get_by_label("Login", exact=True).fill(e2e_long_login_account.login)
    page.get_by_label("Password", exact=True).fill(e2e_long_login_account.password)
    page.get_by_role("button", name="Log in").click()
    page.wait_for_url("**/")

    assert_fits(page, "the home page with a 64-character login")


def test_lists_with_rows_and_actions_fit_a_320_px_screen(
    signed_in, page: Page, unlinked_doctor_account, booked_appointments, patient_name, db_engine
):
    """Reproduces the defect found in #379: with appointments in the list, the hidden texts of
    the "Change", "Cancel" and "Record consultation" links widened the page to 657 px, although
    the table itself scrolls inside its region. The empty lists of the test above fit."""
    with Session(db_engine) as session:
        patient = Patient(full_name=f"{patient_name} Ana", date_of_birth=date(1990, 5, 17))
        session.add_all(
            [
                Appointment(
                    patient=patient,
                    doctor_id=booked_appointments,
                    appointment_date=day,
                    start_time=clock(9),
                    reason="Synthetic follow-up visit",
                )
                for day in (date.today(), date.today() + timedelta(days=7))
            ]
        )
        session.commit()
    reception = signed_in(Role.RECEPTIONIST)
    log_in(page, unlinked_doctor_account)  # the doctor of the appointments
    for browser_page, who in ((reception, "receptionist"), (page, "doctor")):
        browser_page.set_viewport_size(SMALL_SCREEN)
        browser_page.goto("/appointments")
        assert browser_page.get_by_role("row").count() == 3, "the header and two appointments"
        assert_fits(browser_page, f"the appointment list with rows for the {who}")
    reception.goto(f"/patients?q={patient_name}")
    assert_fits(reception, "the patient search with a result")
