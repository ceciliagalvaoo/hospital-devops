"""Application under test and synthetic accounts for the Playwright end-to-end tests.

With ``BASE_URL`` set, the tests run against that running application: in CI, the container
of the image built for the commit, started by ``ci/container.sh`` against the test database
(Lab 10, #310). Without it, a server runs in a background thread of the test process, on a
free local port, against the isolated test database. Either way the tests prepare and check
their data in the test database, and pytest-playwright's ``page`` fixture opens its pages
relative to ``base_url``.
"""

import os
import socket
import threading
import time
import urllib.request
import uuid
from dataclasses import dataclass
from datetime import date
from datetime import time as clock

import pytest
import uvicorn
from playwright.sync_api import Page
from sqlalchemy import delete, select
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from app import db
from app.main import app
from app.models import (
    Appointment,
    AppointmentStatus,
    AvailabilityRange,
    Doctor,
    MedicalRecord,
    Patient,
    Role,
    Specialisation,
    StaffAccount,
    Weekday,
)
from tests.database import get_test_database_url
from tests.e2e.browser import log_in

PASSWORD = "synthetic-e2e-password"
STARTUP_TIMEOUT_SECONDS = 15


@dataclass(frozen=True)
class E2EAccount:
    login: str
    role: Role
    password: str = PASSWORD


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@pytest.fixture(scope="session")
def e2e_accounts(db_engine: Engine) -> dict[Role, E2EAccount]:
    """One committed synthetic account per role, removed (with its sessions) afterwards."""
    accounts = {role: E2EAccount(f"e2e.{role.value}", role) for role in Role}
    with Session(db_engine) as session:
        for account in accounts.values():
            staff = StaffAccount(login=account.login, role=account.role)
            staff.set_password(account.password)
            session.add(staff)
        session.commit()
    yield accounts
    with Session(db_engine) as session:
        logins = [account.login for account in accounts.values()]
        session.execute(delete(StaffAccount).where(StaffAccount.login.in_(logins)))
        session.commit()


@pytest.fixture(scope="session")
def e2e_long_login_account(db_engine: Engine) -> E2EAccount:
    """A synthetic administrator with the longest allowed login (64 characters)."""
    account = E2EAccount("e2e." + "a" * 60, Role.ADMINISTRATOR)
    with Session(db_engine) as session:
        staff = StaffAccount(login=account.login, role=account.role)
        staff.set_password(account.password)
        session.add(staff)
        session.commit()
    yield account
    with Session(db_engine) as session:
        session.execute(delete(StaffAccount).where(StaffAccount.login == account.login))
        session.commit()


def _wait_until_healthy(url: str) -> None:
    """Fail unless the running application answers 200 on its health endpoint."""
    deadline = time.monotonic() + STARTUP_TIMEOUT_SECONDS
    while True:
        try:
            with urllib.request.urlopen(f"{url}/health", timeout=2) as response:
                if response.status == 200:
                    return
        except OSError:
            pass
        if time.monotonic() > deadline:
            pytest.fail(f"The application at BASE_URL={url} is not healthy.")
        time.sleep(0.2)


@pytest.fixture(scope="session")
def live_server(db_engine: Engine, e2e_accounts) -> str:
    """The URL of the application under test: ``BASE_URL`` when it is set, otherwise an
    application run with Uvicorn in the test process against the test database."""
    external = os.environ.get("BASE_URL", "").rstrip("/")
    if external:
        _wait_until_healthy(external)
        yield external
        return

    previous = os.environ.get("DATABASE_URL")
    os.environ["DATABASE_URL"] = get_test_database_url()
    db.get_engine.cache_clear()

    port = _free_port()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + STARTUP_TIMEOUT_SECONDS
    while not server.started:
        if not thread.is_alive() or time.monotonic() > deadline:
            pytest.fail("The application server did not start.")
        time.sleep(0.05)

    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        server.should_exit = True
        thread.join(timeout=10)
        if previous is None:
            os.environ.pop("DATABASE_URL", None)
        else:
            os.environ["DATABASE_URL"] = previous
        db.get_engine.cache_clear()


@pytest.fixture(scope="session")
def base_url(live_server: str) -> str:
    """Point pytest-playwright's relative page.goto() calls at the live server."""
    return live_server


@pytest.fixture(scope="session")
def saved_logins(browser, base_url: str, e2e_accounts, tmp_path_factory) -> dict[Role, str]:
    """Log in once per role through the form, and save each browser state (the session and
    CSRF cookies) to a file, as a Playwright setup project does (Lab 12, Task 4.1). The files
    hold live sessions, so they are written to pytest's temporary directory, never to the
    repository; the sessions last 8 hours, far longer than a run."""
    folder = tmp_path_factory.mktemp("saved-logins")
    paths = {}
    for role, account in e2e_accounts.items():
        context = browser.new_context(base_url=base_url)
        log_in(context.new_page(), account)
        paths[role] = str(folder / f"{role.value}.json")
        context.storage_state(path=paths[role])
        context.close()
    return paths


@pytest.fixture
def signed_in(browser, base_url: str, saved_logins):
    """Open a page already logged in as the e2e account of a role, from its saved state, in a
    browser context of its own: ``page = signed_in(Role.RECEPTIONIST)``. Tests of the login
    itself, of logging out (which ends the saved session on the server for every later test)
    and of deactivated or per-test accounts use the empty ``page`` and log in through the form."""
    contexts = []

    def open_as(role: Role) -> Page:
        context = browser.new_context(base_url=base_url, storage_state=saved_logins[role])
        contexts.append(context)
        page = context.new_page()
        page.goto("/")  # where the login form leads
        return page

    yield open_as
    for context in contexts:
        context.close()


@pytest.fixture
def patient_name(db_engine: Engine):
    """A unique synthetic patient name prefix for one test. The live server commits to the
    test database, so every patient whose name starts with it is deleted afterwards."""
    prefix = f"E2E Synthetic {uuid.uuid4().hex[:8]}"
    yield prefix
    with Session(db_engine) as session:
        session.execute(delete(Patient).where(Patient.full_name.startswith(prefix)))
        session.commit()


@pytest.fixture
def unlinked_doctor_account(db_engine: Engine) -> E2EAccount:
    """A synthetic doctor account without a doctor profile, for one test. Its profile, if
    the test creates one, is deleted first, because the account cannot be deleted while it
    has a profile."""
    account = E2EAccount(f"e2e.doctor.{uuid.uuid4().hex[:8]}", Role.DOCTOR)
    with Session(db_engine) as session:
        staff = StaffAccount(login=account.login, role=account.role)
        staff.set_password(account.password)
        session.add(staff)
        session.commit()
        staff_id = staff.id
    yield account
    with Session(db_engine) as session:
        session.execute(delete(Doctor).where(Doctor.staff_account_id == staff_id))
        session.execute(delete(StaffAccount).where(StaffAccount.id == staff_id))
        session.commit()


@pytest.fixture
def new_account_login(db_engine: Engine):
    """A unique login for an account that the test creates through the pages. The account
    is deleted afterwards; its sessions are deleted with it."""
    login = f"e2e.new.{uuid.uuid4().hex[:8]}"
    yield login
    with Session(db_engine) as session:
        session.execute(delete(StaffAccount).where(StaffAccount.login == login))
        session.commit()


@pytest.fixture
def doctor_profile(unlinked_doctor_account: E2EAccount, db_engine: Engine) -> int:
    """A synthetic doctor profile with two weekly ranges, for one test; return its id. The
    profile and its account are deleted by ``unlinked_doctor_account``."""
    with Session(db_engine) as session:
        staff = session.scalar(
            select(StaffAccount).where(StaffAccount.login == unlinked_doctor_account.login)
        )
        doctor = Doctor(
            account=staff, full_name="Dr Synthetic Edit", specialisation=Specialisation.CARDIOLOGY
        )
        doctor.availability = [
            AvailabilityRange(weekday=Weekday.MONDAY, start_time=clock(8), end_time=clock(12)),
            AvailabilityRange(weekday=Weekday.WEDNESDAY, start_time=clock(14), end_time=clock(18)),
        ]
        session.add(doctor)
        session.commit()
        return doctor.id


@pytest.fixture
def receptionist_to_deactivate(db_engine: Engine) -> E2EAccount:
    """A synthetic active receptionist account for one test, which may deactivate it. The
    account is deleted afterwards; its sessions are deleted with it."""
    account = E2EAccount(f"e2e.leaver.{uuid.uuid4().hex[:8]}", Role.RECEPTIONIST)
    with Session(db_engine) as session:
        staff = StaffAccount(login=account.login, role=account.role)
        staff.set_password(account.password)
        session.add(staff)
        session.commit()
    yield account
    with Session(db_engine) as session:
        session.execute(delete(StaffAccount).where(StaffAccount.login == account.login))
        session.commit()


@pytest.fixture
def booked_appointments(db_engine: Engine, doctor_profile: int, patient_name: str) -> int:
    """The doctor of ``doctor_profile`` for a booking test; return its id. Appointments are
    never deleted by the application and keep their doctor and patient from being deleted,
    so the test's appointments are deleted first, before the profile and the patients."""
    yield doctor_profile
    with Session(db_engine) as session:
        session.execute(delete(Appointment).where(Appointment.doctor_id == doctor_profile))
        session.commit()


@pytest.fixture
def two_doctors(db_engine: Engine, patient_name: str):
    """Two synthetic doctors with their own accounts and appointments for one test (US-05,
    US-06): the first has a scheduled appointment with Ana and a completed one with Bruno, the
    second a scheduled one with Carla. Medical records (US-07) and the
    appointments are deleted first, then the profiles and accounts; the patients are deleted by
    ``patient_name``."""
    tag = uuid.uuid4().hex[:8]
    accounts = [E2EAccount(f"e2e.doctor.{n}.{tag}", Role.DOCTOR) for n in ("one", "two")]
    with Session(db_engine) as session:
        patients = [
            Patient(full_name=f"{patient_name} {name}", date_of_birth=date(1990, 5, 17))
            for name in ("Ana", "Bruno", "Carla")
        ]
        doctors = []
        for account, name in zip(accounts, ("Dr One Synthetic", "Dr Two Synthetic"), strict=True):
            staff = StaffAccount(login=account.login, role=account.role)
            staff.set_password(account.password)
            doctors.append(
                Doctor(account=staff, full_name=name, specialisation=Specialisation.CARDIOLOGY)
            )
        plan = [
            (doctors[0], patients[0], date(2027, 3, 1), clock(9), AppointmentStatus.SCHEDULED),
            (doctors[0], patients[1], date(2027, 3, 2), clock(10), AppointmentStatus.COMPLETED),
            (doctors[1], patients[2], date(2027, 3, 1), clock(8, 30), AppointmentStatus.SCHEDULED),
        ]
        appointments = [
            Appointment(
                doctor=doctor,
                patient=patient,
                appointment_date=day,
                start_time=start,
                reason="Synthetic reason",
                status=status,
            )
            for doctor, patient, day, start, status in plan
        ]
        session.add_all([*patients, *doctors, *appointments])
        session.commit()
        ids = [doctor.id for doctor in doctors]
        appointment_ids = [appointment.id for appointment in appointments]
        patient_ids = [patient.id for patient in patients]
    yield {
        "accounts": accounts,
        "appointments": appointment_ids,
        "patients": patient_name,
        "patient_ids": patient_ids,
        "doctor_ids": ids,
    }
    with Session(db_engine) as session:
        session.execute(delete(MedicalRecord).where(MedicalRecord.doctor_id.in_(ids)))
        session.execute(delete(Appointment).where(Appointment.doctor_id.in_(ids)))
        session.execute(delete(Doctor).where(Doctor.id.in_(ids)))
        logins = [account.login for account in accounts]
        session.execute(delete(StaffAccount).where(StaffAccount.login.in_(logins)))
        session.commit()
