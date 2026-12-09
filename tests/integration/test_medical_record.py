"""Integration tests for the medical record model and its migration (T-07.1).

Synthetic data only. Recording a consultation is T-07.2 (#110) and its tests T-07.4 (#112).
"""

from datetime import date, time

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

from app.models import (
    DIAGNOSIS_MAX_LENGTH,
    NOTES_MAX_LENGTH,
    Appointment,
    AppointmentStatus,
    Doctor,
    MedicalRecord,
    Patient,
    Role,
    Specialisation,
    StaffAccount,
)

DAY = date(2027, 3, 1)


def make_doctor(db_session, login: str) -> Doctor:
    account = StaffAccount(login=login, role=Role.DOCTOR)
    account.set_password("synthetic-password")
    doctor = Doctor(
        account=account, full_name="Dr Synthetic", specialisation=Specialisation.NEUROLOGY
    )
    db_session.add(doctor)
    db_session.commit()
    return doctor


def make_patient(db_session, name: str = "Synthetic Patient") -> Patient:
    patient = Patient(full_name=name, date_of_birth=date(1990, 5, 17))
    db_session.add(patient)
    db_session.commit()
    return patient


@pytest.fixture
def appointment(db_session) -> Appointment:
    booked = Appointment(
        patient=make_patient(db_session),
        doctor=make_doctor(db_session, "synthetic.doctor"),
        appointment_date=DAY,
        start_time=time(9),
        reason="Synthetic follow-up",
        status=AppointmentStatus.COMPLETED,
    )
    db_session.add(booked)
    db_session.commit()
    return booked


def insert(db_session, appointment, **values):
    row = {
        "appointment": appointment.id,
        "patient": appointment.patient_id,
        "doctor": appointment.doctor_id,
        "visit": DAY,
        "diagnosis": "Synthetic diagnosis",
        "notes": "Synthetic notes",
    } | values
    db_session.execute(
        text(
            "INSERT INTO medical_records (appointment_id, patient_id, doctor_id, visit_date, "
            "diagnosis, notes) VALUES (:appointment, :patient, :doctor, :visit, :diagnosis, "
            ":notes)"
        ),
        row,
    )


def test_a_record_is_saved_with_its_appointment_patient_and_doctor(db_session, appointment):
    db_session.add(
        MedicalRecord(
            appointment=appointment,
            patient=appointment.patient,
            doctor=appointment.doctor,
            visit_date=DAY,
            diagnosis="Synthetic diagnosis",
            notes="Synthetic notes about the visit.",
        )
    )
    db_session.commit()

    saved = db_session.scalars(select(MedicalRecord)).one()
    assert (saved.appointment_id, saved.patient_id, saved.doctor_id) == (
        appointment.id,
        appointment.patient_id,
        appointment.doctor_id,
    )
    assert (saved.visit_date, saved.diagnosis, saved.notes) == (
        DAY,
        "Synthetic diagnosis",
        "Synthetic notes about the visit.",
    )
    assert saved.created_at is not None
    assert saved.appointment is appointment and saved.patient is appointment.patient


def test_an_appointment_has_at_most_one_record(db_session, appointment):
    insert(db_session, appointment)

    with pytest.raises(IntegrityError, match="uq_medical_records_appointment_id"):
        insert(db_session, appointment, diagnosis="Second synthetic diagnosis")


@pytest.mark.parametrize("field", ["patient", "doctor"])
def test_the_records_patient_and_doctor_must_be_the_appointments(db_session, appointment, field):
    other = (
        make_patient(db_session, "Other Synthetic Patient").id
        if field == "patient"
        else make_doctor(db_session, "synthetic.doctor.other").id
    )

    with pytest.raises(IntegrityError, match="fk_medical_records_appointment_id_appointments"):
        insert(db_session, appointment, **{field: other})


@pytest.mark.parametrize(
    ("values", "constraint"),
    [
        ({"diagnosis": "  "}, "ck_medical_records_diagnosis_not_blank"),
        ({"notes": " \n\t "}, "ck_medical_records_notes_not_blank"),
        ({"diagnosis": None}, "diagnosis"),
        ({"notes": None}, "notes"),
        ({"visit": None}, "visit_date"),
    ],
    ids=["blank-diagnosis", "blank-notes", "no-diagnosis", "no-notes", "no-visit-date"],
)
def test_incomplete_records_are_rejected_by_the_database(
    db_session, appointment, values, constraint
):
    with pytest.raises(IntegrityError, match=constraint):
        insert(db_session, appointment, **values)


@pytest.mark.parametrize(
    ("field", "limit"), [("diagnosis", DIAGNOSIS_MAX_LENGTH), ("notes", NOTES_MAX_LENGTH)]
)
def test_the_clinical_fields_have_a_maximum_length(db_session, appointment, field, limit):
    insert(db_session, appointment, **{field: "x" * limit})
    db_session.execute(text("DELETE FROM medical_records"))

    with pytest.raises(Exception, match="value too long"):
        insert(db_session, appointment, **{field: "x" * (limit + 1)})


def test_an_appointment_with_a_record_cannot_be_deleted(db_session, appointment):
    # Its patient and doctor are already kept by the appointment (T-04.1).
    insert(db_session, appointment)

    with pytest.raises(IntegrityError, match="fk_medical_records_appointment_id_appointments"):
        db_session.execute(text("DELETE FROM appointments"))


def test_the_limits_agreed_with_the_product_owner():
    assert (DIAGNOSIS_MAX_LENGTH, NOTES_MAX_LENGTH) == (200, 4000)
