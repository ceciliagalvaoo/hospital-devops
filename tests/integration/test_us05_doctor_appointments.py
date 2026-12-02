"""Acceptance and access tests of US-05, view my appointments (T-05.3, #85).

Every case reads appointments through both channels: the JSON API (`GET /api/appointments`,
`GET /api/appointments/<id>`) and the appointments page (`GET /appointments`). Synthetic data only.
"""

import re
from datetime import date, time
from html import unescape

import pytest
from fastapi.testclient import TestClient

from app.access import NOT_AUTHENTICATED
from app.db import get_session
from app.main import app
from app.models import (
    Appointment,
    AppointmentStatus,
    Doctor,
    Patient,
    Role,
    Specialisation,
    StaffAccount,
)
from app.routes.appointments import NOT_YOUR_APPOINTMENT
from tests.csrf import csrf_headers

PASSWORD = "synthetic-password"
HTML = {"Accept": "text/html"}
JSON = {"Accept": "application/json"}
CHANNELS = ["api", "page"]


@pytest.fixture
def client(db_session):
    app.dependency_overrides[get_session] = lambda: db_session
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.pop(get_session, None)


def account(db_session, login: str, role: Role) -> StaffAccount:
    staff = StaffAccount(login=login, role=role)
    staff.set_password(PASSWORD)
    db_session.add(staff)
    db_session.commit()
    return staff


def log_in(client, login: str) -> None:
    data = {"login": login, "password": PASSWORD}
    assert client.post("/auth/login", data=data, headers=csrf_headers(client)).status_code == 200


def make_doctor(db_session, login: str, name: str) -> Doctor:
    doctor = Doctor(
        account=account(db_session, login, Role.DOCTOR),
        full_name=name,
        specialisation=Specialisation.CARDIOLOGY,
    )
    db_session.add(doctor)
    db_session.commit()
    return doctor


@pytest.fixture
def clinic(db_session):
    """Two doctors, two patients and appointments of every status, booked out of order."""
    ana = Patient(full_name="Ana Synthetic", date_of_birth=date(1990, 5, 17))
    bruno = Patient(full_name="Bruno Synthetic", date_of_birth=date(1985, 1, 2))
    db_session.add_all([ana, bruno])
    first = make_doctor(db_session, "synthetic.doctor.first", "Dr First")
    second = make_doctor(db_session, "synthetic.doctor.second", "Dr Second")
    plan = [
        (first, bruno, date(2027, 3, 3), time(10), AppointmentStatus.SCHEDULED),
        (second, ana, date(2027, 3, 1), time(8), AppointmentStatus.SCHEDULED),
        (first, ana, date(2027, 3, 1), time(11, 30), AppointmentStatus.COMPLETED),
        (second, bruno, date(2027, 3, 2), time(9), AppointmentStatus.CANCELLED),
        (first, ana, date(2027, 3, 1), time(9), AppointmentStatus.CANCELLED),
    ]
    booked = {}
    for doctor, patient, day, start, status in plan:
        appointment = Appointment(
            patient=patient,
            doctor=doctor,
            appointment_date=day,
            start_time=start,
            reason="Synthetic reason",
            status=status,
        )
        db_session.add(appointment)
        db_session.commit()
        booked[(doctor.full_name, day, start)] = appointment.id
    return {"first": first, "second": second, "booked": booked}


def own_of(clinic, name: str) -> list[int]:
    return [i for (doctor, _, _), i in clinic["booked"].items() if doctor == name]


def listed(client, channel: str, query: str = "") -> list[tuple[str, str, str]]:
    """The (date, time, status) of each listed appointment, in the order shown."""
    if channel == "api":
        response = client.get(f"/api/appointments{query}", headers=JSON)
        assert response.status_code == 200
        return [(a["appointment_date"], a["start_time"], a["status"]) for a in response.json()]
    response = client.get(f"/appointments{query}", headers=HTML)
    assert response.status_code == 200
    body = re.search(r"<tbody>(.*?)</tbody>", response.text, re.S)
    rows = re.findall(r"<tr[^>]*>(.*?)</tr>", body.group(1), re.S) if body else []
    result = []
    for row in rows:
        cells = [
            " ".join(unescape(re.sub(r"<[^>]+>", " ", cell)).split())
            for cell in re.findall(r"<td[^>]*>(.*?)</td>", row, re.S)
        ]
        result.append((cells[0].split()[1], cells[1].split("–")[0], cells[-1].lower()))
    return result


FIRST_OWN = [
    ("2027-03-01", "09:00", "cancelled"),
    ("2027-03-01", "11:30", "completed"),
    ("2027-03-03", "10:00", "scheduled"),
]


# ---------------------------------------------------------------- criterion 1: own appointments


@pytest.mark.parametrize("channel", CHANNELS)
def test_a_doctor_sees_only_their_appointments_with_date_time_and_status(
    client, db_session, clinic, channel
):
    log_in(client, "synthetic.doctor.first")

    assert listed(client, channel) == FIRST_OWN


@pytest.mark.parametrize("channel", CHANNELS)
def test_each_doctor_has_a_separate_list(client, db_session, clinic, channel):
    log_in(client, "synthetic.doctor.second")

    assert listed(client, channel) == [
        ("2027-03-01", "08:00", "scheduled"),
        ("2027-03-02", "09:00", "cancelled"),
    ]


@pytest.mark.parametrize("channel", CHANNELS)
@pytest.mark.parametrize("query", ["?doctor_id={second}", "?doctor={second}&all=1"])
def test_query_parameters_cannot_widen_a_doctors_list(client, db_session, clinic, channel, query):
    log_in(client, "synthetic.doctor.first")

    assert listed(client, channel, query.format(second=clinic["second"].id)) == FIRST_OWN


@pytest.mark.parametrize("channel", CHANNELS)
def test_a_doctor_account_without_a_profile_sees_no_appointment(
    client, db_session, clinic, channel
):
    account(db_session, "synthetic.doctor.unlinked", Role.DOCTOR)
    log_in(client, "synthetic.doctor.unlinked")

    assert listed(client, channel) == []


@pytest.mark.parametrize("channel", CHANNELS)
@pytest.mark.parametrize("role", [Role.RECEPTIONIST, Role.ADMINISTRATOR], ids=str)
def test_receptionists_and_administrators_see_every_appointment(
    client, db_session, clinic, channel, role
):
    account(db_session, f"synthetic.{role.value}", role)
    log_in(client, f"synthetic.{role.value}")

    assert len(listed(client, channel)) == 5


# ---------------------------------------------------------------- criterion 2: another doctor's


def test_a_doctor_is_refused_every_appointment_of_another_doctor(client, db_session, clinic):
    log_in(client, "synthetic.doctor.first")

    for appointment_id in own_of(clinic, "Dr Second"):
        response = client.get(f"/api/appointments/{appointment_id}", headers=JSON)
        assert (response.status_code, response.json()) == (403, {"detail": NOT_YOUR_APPOINTMENT})
    for appointment_id in own_of(clinic, "Dr First"):
        assert client.get(f"/api/appointments/{appointment_id}", headers=JSON).status_code == 200


def test_a_doctor_without_a_profile_is_refused_every_appointment(client, db_session, clinic):
    account(db_session, "synthetic.doctor.unlinked", Role.DOCTOR)
    log_in(client, "synthetic.doctor.unlinked")

    for appointment_id in clinic["booked"].values():
        assert client.get(f"/api/appointments/{appointment_id}", headers=JSON).status_code == 403


def test_staff_may_read_any_appointment(client, db_session, clinic):
    account(db_session, "synthetic.receptionist", Role.RECEPTIONIST)
    log_in(client, "synthetic.receptionist")

    for appointment_id in clinic["booked"].values():
        assert client.get(f"/api/appointments/{appointment_id}", headers=JSON).status_code == 200


# ---------------------------------------------------------------- without a valid session


@pytest.mark.parametrize(
    "path", ["/api/appointments", "/appointments", "/api/appointments/{id}"], ids=str
)
def test_appointments_need_a_session(client, db_session, clinic, path):
    target = path.format(id=own_of(clinic, "Dr First")[0])

    response = client.get(target, headers=JSON if target.startswith("/api") else HTML)

    assert response.status_code == 401
    if target.startswith("/api"):
        assert response.json() == {"detail": NOT_AUTHENTICATED}
    else:
        assert "Please log in to continue." in response.text


def test_a_deactivated_doctor_can_no_longer_read_appointments(client, db_session, clinic):
    log_in(client, "synthetic.doctor.first")
    clinic["first"].account.is_active = False
    db_session.commit()

    assert client.get("/api/appointments", headers=JSON).status_code == 401
    assert client.get("/appointments", headers=HTML).status_code == 401
