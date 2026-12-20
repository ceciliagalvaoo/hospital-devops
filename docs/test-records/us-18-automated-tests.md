# US-18 automated tests

This document maps each acceptance criterion of US-18, export authorised data ([backlog.md](../backlog.md) §3), and each case of its test tasks to the automated tests that verify them. All tests use synthetic accounts, doctors and patients, never real data, and a fixed hospital clock. The integration tests run in the `Integration tests` job of CI on every pull request, the unit tests in the `Unit tests` job; the browser end-to-end tests (T-18.4, #124) run with `pytest -m e2e` in the `E2E` job, against the container of the image built for the commit, and the download journey also in Firefox (`ui_smoke`).

What the export holds is a decision of the Product Owner (2026-12-20, [architecture.md](../architecture.md) §8): one row per consultation the doctor recorded, never other doctors' records, without the patient's phone or e-mail, in the columns `record_number`, `patient_name`, `date_of_birth`, `visit_date`, `appointment_date`, `appointment_time`, `reason`, `diagnosis` and `notes`.

Run them locally against the test database ([testing.md](../development/testing.md)):

```bash
pytest tests/test_export_rules.py tests/integration/test_consultation_export.py tests/integration/test_us18_export.py
pytest -m e2e tests/e2e/test_export_consultations.py   # browser end-to-end tests
```

## Test modules

| Module | Tests | Scope |
| --- | --- | --- |
| `tests/test_export_rules.py` | 3 functions (17 cases) | unit tests of the neutralisation and of the documented columns (T-18.1, #121) |
| `tests/integration/test_consultation_export.py` | 13 functions (16 cases) | the export and its route (T-18.1, #121), the records page with the export action and the download response (T-18.2, #122), with records written to the database directly |
| `tests/e2e/test_export_consultations.py` | 2 functions (3 cases) | browser end-to-end (T-18.4, #124): a doctor records a consultation with a formula as the diagnosis, opens *Medical records*, downloads the file and checks its name, byte order mark, header and only row, without the second doctor's record of the same patient or the phone; receptionists and administrators have no link and are refused the page and the file, and a browser without a session gets HTTP 401 |
| `tests/integration/test_us18_export.py` | 42 cases | the acceptance and access tests of T-18.3 (#123): the patients registered and booked by a receptionist through the API, the consultations recorded by the doctor through the API and the consultation form, then exported |

## Acceptance criteria

| US-18 acceptance criterion | Verified by |
| --- | --- |
| Given an authenticated doctor, when they export data, then the CSV file contains only authorised data for their own patients, using the documented columns. | `test_us18_export.py::test_a_doctor_exports_only_their_own_consultations_in_the_documented_columns` (every column of a row; a shared patient's record by another doctor and another doctor's patient left out; no phone), `::test_the_second_doctor_exports_their_own_rows_only`, `::test_appointments_without_a_consultation_are_not_exported` (scheduled and cancelled), `::test_a_deactivated_patients_consultations_are_still_exported`, `::test_a_doctor_whose_profile_was_deactivated_still_exports_their_consultations`; in a browser: `test_export_consultations.py::test_a_doctor_downloads_a_csv_with_only_their_own_consultation` |
| Given exported values that begin with spreadsheet-formula characters, when the CSV file is generated, then those values are neutralised. | `::test_formula_values_entered_in_the_forms_are_neutralised` (`=`, `+`, `-`, `@` and a `HYPERLINK` formula in the patient's name, the reason, the diagnosis and the notes, each through the application's forms, with the other values unchanged), `::test_values_the_forms_would_strip_are_neutralised_as_well` (a tab, a carriage return and spaces before a formula, written to the database directly), `::test_dates_times_and_record_numbers_are_never_quoted`; unit tests: `test_export_rules.py`; in a browser: the diagnosis `=1+1 …` typed in the consultation form is downloaded with a leading quote |
| Given a receptionist or administrator, when they attempt an export, then the system refuses the action. | `::test_receptionists_and_administrators_are_refused_the_export` (both roles, as an API client and as a browser: HTTP 403, no data and no attachment, and the records page refused without the export link); in a browser: `test_export_consultations.py::test_other_roles_have_no_export_and_are_refused_it` (no *Medical records* link, "Access denied" at the page, HTTP 403 for the file, and HTTP 401 without a session) |

## Cases of T-18.3

| Case | Verified by |
| --- | --- |
| Authorisation | criteria 1 and 3 above; without a valid session ([requirements.md](../requirements.md) §2.4): `::test_an_export_without_a_session_is_refused` (HTTP 401, the login page for a browser), `::test_a_deactivated_doctor_account_can_no_longer_export` (the doctor's open session is refused after an administrator deactivates the account) |
| Excluded records | criterion 1 above: other doctors' records, also of a shared patient; appointments without a consultation; the contact details |
| Headers | `::test_the_response_is_a_dated_csv_attachment_that_is_not_stored` (`text/csv; charset=utf-8`, the attachment `consultations-<date>.csv` with the hospital's date, `no-store`, the byte order mark, the header row and CRLF line ends) |
| Escaping | `::test_commas_quotes_line_breaks_and_accents_survive_the_round_trip` (commas, doubled quotes, semicolons, line breaks in the notes and accented names read back unchanged) |
| Empty output | `::test_a_doctor_without_consultations_gets_only_the_header` (a booked appointment and another doctor's consultation), `::test_a_doctor_account_without_a_profile_gets_only_the_header` |
| Spreadsheet-formula input | criterion 2 above |

## Mutation checks

Each of these faults in the application code made tests of `test_us18_export.py` fail: every doctor's records exported; the records of the doctor's patients exported whoever wrote them (the scope of the medical history, US-08); spaces before a formula not handled; a tab or a carriage return not handled; `-` not handled; the reason not neutralised; LF line ends; no quoting of commas and line breaks; no byte order mark; the export open to every role; a phone column added.

The forms strip leading spaces, tabs and carriage returns, so those cases cannot be reached through the application; the export neutralises them anyway, which the database-written cases check.

The end-to-end test fails when every doctor's records are exported, when the diagnosis is not neutralised, without the byte order mark, when the export is open to every role, when receptionists see the *Medical records* link and when the phone is exported. Removing only the attachment header or only the `download` attribute of the link leaves it passing, since either one makes the browser download the file; each is checked by `test_consultation_export.py`, and removing both made the end-to-end test fail (the file was named `export.csv`).

A finding of the end-to-end test: browsers submit the line breaks of a text area as CRLF, as HTML form submission defines, so notes typed in the consultation form are saved, shown and exported with CRLF line breaks inside their quoted cell.
