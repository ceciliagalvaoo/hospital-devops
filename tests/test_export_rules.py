"""Unit tests for the neutralisation of spreadsheet formulas in the CSV export (T-18.1).
Synthetic data only."""

import pytest

from app.export import COLUMNS, neutralise


@pytest.mark.parametrize(
    "value",
    [
        "=1+1",
        "+351 912 345 678",
        "-2 kg since the last visit",
        "@SUM(A1:A2)",
        "\tindented",
        "\rcarriage return",
        '=HYPERLINK("http://example.invalid","click")',
        "  =1+1",  # spaces before the formula
        " @SUM(A1)",
    ],
)
def test_a_value_beginning_with_a_formula_character_is_kept_as_text(value):
    assert neutralise(value) == "'" + value


@pytest.mark.parametrize(
    "value",
    [
        "Hypertension",
        "Blood pressure 14/9, return in 2 weeks",
        "Patient said: =1+1 is not a formula here",
        "E2E-1 (synthetic)",
        "'already quoted",
        "",
        "Ana Maria de Souza",
    ],
)
def test_other_values_are_unchanged(value):
    assert neutralise(value) == value


def test_the_documented_columns_leave_out_the_contact_details():
    assert COLUMNS == (
        "record_number",
        "patient_name",
        "date_of_birth",
        "visit_date",
        "appointment_date",
        "appointment_time",
        "reason",
        "diagnosis",
        "notes",
    )
    assert not {"phone", "email"} & set(COLUMNS)
