"""End-to-end test of US-05 in a browser: two doctors see separate appointment lists, and a
doctor is refused another doctor's appointment through a direct request (T-05.4). Synthetic
data only; the ``two_doctors`` fixture deletes the appointments, profiles and accounts."""

import pytest
from playwright.sync_api import Page, expect

from app.routes.appointments import NOT_YOUR_APPOINTMENT
from tests.e2e.browser import log_in

pytestmark = pytest.mark.e2e


def open_my_appointments(page: Page) -> list[str]:
    page.get_by_role("navigation", name="Main").get_by_role("link", name="Appointments").click()
    expect(page.get_by_role("heading", level=1)).to_have_text("Appointments")
    expect(
        page.get_by_text("Your own appointments: only the patients booked with you.")
    ).to_be_visible()
    return [" ".join(row.split()) for row in page.locator("tbody tr").all_inner_texts()]


def test_two_doctors_see_only_their_own_appointments(page: Page, two_doctors):
    first, second = two_doctors["accounts"]
    name = two_doctors["patients"]

    log_in(page, first)
    rows = open_my_appointments(page)
    assert len(rows) == 2
    assert rows[0].startswith("Mon 2027-03-01 09:00–09:30") and f"{name} Ana" in rows[0]
    assert rows[0].endswith("Scheduled")
    assert rows[1].startswith("Tue 2027-03-02 10:00–10:30") and f"{name} Bruno" in rows[1]
    assert rows[1].endswith("Completed")
    expect(page.get_by_text(f"{name} Carla")).to_have_count(0)  # the other doctor's patient
    expect(page.get_by_role("link", name="Book an appointment")).to_have_count(0)
    page.get_by_role("button", name="Log out").click()

    log_in(page, second)
    rows = open_my_appointments(page)
    assert len(rows) == 1
    assert rows[0].startswith("Mon 2027-03-01 08:30–09:00") and f"{name} Carla" in rows[0]
    expect(page.get_by_text(f"{name} Ana")).to_have_count(0)


def test_a_direct_request_for_another_doctors_appointment_is_refused(page: Page, two_doctors):
    first, _ = two_doctors["accounts"]
    own_one, own_two, other = two_doctors["appointments"]
    log_in(page, first)

    # The browser's session, as a doctor who changes the id in the address.
    for appointment_id in (own_one, own_two):
        assert page.request.get(f"/api/appointments/{appointment_id}").status == 200
    refused = page.request.get(f"/api/appointments/{other}")

    assert refused.status == 403
    assert refused.json() == {"detail": NOT_YOUR_APPOINTMENT}
