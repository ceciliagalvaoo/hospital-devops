"""Page objects of the end-to-end tests (Lab 12, Task 4.2): the locators and actions of the
pages that the tests use most, so that a change of a page is made in one place. They hold no
assertions about a test's purpose; those stay in the tests."""

import re
from datetime import date

from playwright.sync_api import Locator, Page


class LoginPage:
    def __init__(self, page: Page) -> None:
        self.page = page
        self.login = page.get_by_label("Login", exact=True)
        self.password = page.get_by_label("Password", exact=True)
        self.submit = page.get_by_role("button", name="Log in")

    def open(self) -> "LoginPage":
        self.page.goto("/login")
        return self

    def log_in(self, login: str, password: str) -> None:
        self.login.fill(login)
        self.password.fill(password)
        self.submit.click()


class AppointmentsPage:
    """The appointments area: the list, its confirmations and its actions."""

    def __init__(self, page: Page) -> None:
        self.page = page
        self.heading = page.get_by_role("heading", level=1)
        self.confirmation = page.get_by_role("status")
        self.highlighted_row = page.locator("tr.highlight")
        self.book_link = page.get_by_role("link", name="Book an appointment")

    def open(self) -> "AppointmentsPage":
        """Through the main navigation, as a user does."""
        main = self.page.get_by_role("navigation", name="Main")
        main.get_by_role("link", name="Appointments").click()
        return self

    def row(self, text: str) -> Locator:
        return self.page.get_by_role("row").filter(has_text=text)

    def change_link(self, patient: str, day: date, start: str) -> Locator:
        name = f"Change the appointment of {patient}, {day.isoformat()} {start}"
        return self.page.get_by_role("link", name=name)

    def cancel_link(self, patient: str, day: date, start: str) -> Locator:
        name = f"Cancel the appointment of {patient}, {day.isoformat()} {start}"
        return self.page.get_by_role("link", name=name)

    def wait_for(self, outcome: str) -> None:
        """Wait for the list after a form: ``outcome`` is booked, updated or cancelled."""
        self.page.wait_for_url(re.compile(rf"/appointments\?{outcome}=\d+$"))


class AppointmentForm:
    """The booking form (US-04) and the edit form (US-11), which share their fields."""

    def __init__(self, page: Page) -> None:
        self.page = page
        self.patient = page.get_by_label("Patient")
        self.doctor = page.get_by_label("Doctor")
        self.date = page.get_by_label("Date")
        self.start_time = page.get_by_label("Start time")
        self.reason = page.get_by_label("Reason")
        self.error_summary = page.get_by_role("alert")

    def open_new(self) -> "AppointmentForm":
        self.page.goto("/appointments/new")
        return self

    def fill(
        self,
        *,
        patient: str | None = None,
        doctor: str | None = None,
        day: date | None = None,
        start: str | None = None,
        reason: str | None = None,
    ) -> "AppointmentForm":
        """Fill the given fields only; the others keep their value."""
        if patient is not None:
            self.patient.select_option(label=patient)
        if doctor is not None:
            self.doctor.select_option(label=doctor)
        if day is not None:
            self.date.fill(day.isoformat())
        if start is not None:
            self.start_time.fill(start)
        if reason is not None:
            self.reason.fill(reason)
        return self

    def book(self) -> None:
        self.page.get_by_role("button", name="Book appointment").click()

    def save(self) -> None:
        self.page.get_by_role("button", name="Save changes").click()
