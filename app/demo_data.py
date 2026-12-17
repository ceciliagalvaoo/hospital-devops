"""Development-only command that loads the synthetic demo dataset (US-25, T-25.1).

The dataset is the one the performance requirement NFR-01 is measured against: a clinic with
staff accounts for 20 concurrent users, 600 patients and twelve weeks of appointments, eight in
the past and four ahead, with the consultation records of the completed ones. Every name,
date of birth, contact detail and clinical text is invented; nothing describes a real person.

It is reproducible: the same seed and the same day give the same rows. Dates are relative to
the day it is loaded, so that the appointments ahead stay in the future, as the booking rules
expect.

Usage: APP_ENV=development SEED_PASSWORD=<password> python -m app.demo_data
"""

import os
import random
import sys
from dataclasses import dataclass
from datetime import date, time, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.appointments import hospital_now
from app.db import get_engine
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
)
from app.security import hash_password

SEED = 2026
PATIENTS = 600
DOCTORS = 15
RECEPTIONISTS = 4
ADMINISTRATORS = 1
WEEKS_BEFORE = 8
WEEKS_AHEAD = 4
APPOINTMENTS_PER_DAY = 8  # of the 18 half-hour slots of a doctor's day
DAY_START = time(8, 0)
DAY_END = time(17, 0)

# Invented names: combinations of common given names and surnames, not people.
GIVEN_NAMES = (
    "Ana", "Bruno", "Clara", "Daniel", "Elena", "Filip", "Greta", "Hugo", "Iva", "Jakov",
    "Klara", "Luka", "Marta", "Nikola", "Olga", "Petar", "Rita", "Sara", "Tomas", "Vera",
)  # fmt: skip
SURNAMES = (
    "Alder", "Brook", "Castell", "Dorn", "Ellery", "Fenwick", "Garrow", "Hollis", "Ivers",
    "Jessop", "Kestrel", "Lindqvist", "Marlow", "Norland", "Orrin", "Pellew", "Quarry",
    "Rowan", "Sallow", "Thorne", "Underhill", "Vance", "Whitlock", "Yarrow",
)  # fmt: skip
REASONS = (
    "Follow-up visit", "First consultation", "Test results", "Routine check-up",
    "Prescription review", "Referral",
)  # fmt: skip
DIAGNOSES = (
    "Tension-type headache", "Seasonal allergic rhinitis", "Essential hypertension",
    "Lower back pain", "Iron deficiency", "Contact dermatitis", "Acute bronchitis",
    "Mild anxiety", "Osteoarthritis of the knee", "Migraine without aura",
)  # fmt: skip
NOTES = (
    "Symptoms for two weeks. Examination normal. Advice given; review in one month.",
    "Stable since the last visit. Treatment continued without change.",
    "Results discussed with the patient. No further tests needed now.",
    "Improving with treatment. Follow-up booked if symptoms return.",
)


@dataclass(frozen=True)
class DemoSummary:
    staff_accounts: int
    doctors: int
    patients: int
    appointments: int
    medical_records: int


def demo_logins() -> list[tuple[str, Role]]:
    """The logins of the demo staff accounts, which the load-test scenarios sign in with."""
    return (
        [(f"demo.reception.{n:02d}", Role.RECEPTIONIST) for n in range(1, RECEPTIONISTS + 1)]
        + [(f"demo.doctor.{n:02d}", Role.DOCTOR) for n in range(1, DOCTORS + 1)]
        + [(f"demo.admin.{n:02d}", Role.ADMINISTRATOR) for n in range(1, ADMINISTRATORS + 1)]
    )


def _slots() -> list[time]:
    slots, minutes = [], DAY_START.hour * 60 + DAY_START.minute
    while minutes < DAY_END.hour * 60 + DAY_END.minute:
        slots.append(time(minutes // 60, minutes % 60))
        minutes += 30
    return slots


def _working_days(today: date) -> list[date]:
    monday = today - timedelta(days=today.weekday())
    first = monday - timedelta(weeks=WEEKS_BEFORE)
    days = (first + timedelta(days=n) for n in range(7 * (WEEKS_BEFORE + WEEKS_AHEAD)))
    return [day for day in days if day.weekday() < 5]


def load_demo_dataset(
    session: Session, password: str, today: date, seed: int = SEED
) -> DemoSummary | None:
    """Add the demo dataset in one transaction (the caller commits). Returns None, and adds
    nothing, when the demo accounts already exist."""
    logins = demo_logins()
    if session.scalar(select(func.count()).where(StaffAccount.login == logins[0][0])):
        return None

    rng = random.Random(seed)
    # One hash for every demo account: hashing 20 times would only slow the load down.
    password_hash = hash_password(password)
    accounts = [StaffAccount(login=login, role=role) for login, role in logins]
    for account in accounts:
        account.password_hash = password_hash
    session.add_all(accounts)

    specialisations = list(Specialisation)
    doctors = []
    for n, account in enumerate(a for a in accounts if a.role is Role.DOCTOR):
        doctor = Doctor(
            account=account,
            full_name=f"Dr {rng.choice(GIVEN_NAMES)} {rng.choice(SURNAMES)}",
            specialisation=specialisations[n % len(specialisations)],
        )
        doctor.availability = [
            AvailabilityRange(weekday=day, start_time=DAY_START, end_time=DAY_END)
            for day in range(5)
        ]
        doctors.append(doctor)
    session.add_all(doctors)

    patients = []
    for n in range(1, PATIENTS + 1):
        born = date(1940, 1, 1) + timedelta(days=rng.randrange(365 * 80))
        patients.append(
            Patient(
                full_name=f"{rng.choice(GIVEN_NAMES)} {rng.choice(SURNAMES)}",
                date_of_birth=born,
                phone=f"+385 1 555 {n:04d}",
                email=f"demo.patient.{n:04d}@example.org",
            )
        )
    session.add_all(patients)
    session.flush()  # ids for the appointments

    slots = _slots()
    appointments, records = [], []
    for day in _working_days(today):
        past = day < today
        for doctor in doctors:
            for start in sorted(rng.sample(slots, APPOINTMENTS_PER_DAY)):
                patient = rng.choice(patients)
                roll = rng.random()
                if past:
                    status = (
                        AppointmentStatus.COMPLETED
                        if roll < 0.85
                        else AppointmentStatus.CANCELLED
                        if roll < 0.95
                        else AppointmentStatus.SCHEDULED  # not recorded yet
                    )
                else:
                    status = (
                        AppointmentStatus.CANCELLED if roll < 0.05 else AppointmentStatus.SCHEDULED
                    )
                appointment = Appointment(
                    patient_id=patient.id,
                    doctor_id=doctor.id,
                    appointment_date=day,
                    start_time=start,
                    reason=rng.choice(REASONS),
                    status=status,
                )
                appointments.append(appointment)
    session.add_all(appointments)
    session.flush()

    for appointment in appointments:
        if appointment.status is AppointmentStatus.COMPLETED:
            records.append(
                MedicalRecord(
                    appointment_id=appointment.id,
                    patient_id=appointment.patient_id,
                    doctor_id=appointment.doctor_id,
                    visit_date=appointment.appointment_date,
                    diagnosis=rng.choice(DIAGNOSES),
                    notes=rng.choice(NOTES),
                )
            )
    session.add_all(records)
    session.flush()
    return DemoSummary(
        staff_accounts=len(accounts),
        doctors=len(doctors),
        patients=len(patients),
        appointments=len(appointments),
        medical_records=len(records),
    )


def main() -> int:
    if os.environ.get("APP_ENV") != "development":
        print("Refusing to load: set APP_ENV=development to run this command.", file=sys.stderr)
        return 1
    password = os.environ.get("SEED_PASSWORD")
    if not password:
        print("Refusing to load: set SEED_PASSWORD for the demo accounts.", file=sys.stderr)
        return 1

    with Session(get_engine()) as session:
        summary = load_demo_dataset(session, password, hospital_now().date())
        session.commit()

    if summary is None:
        print("The demo dataset is already loaded; nothing was changed.")
        return 0
    print(
        f"Loaded the demo dataset: {summary.staff_accounts} staff accounts, "
        f"{summary.doctors} doctors, {summary.patients} patients, "
        f"{summary.appointments} appointments, {summary.medical_records} medical records."
    )
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
