# US-04 manual checks

Manual test cases of T-04.7 (#80): the conflict messages, the messages for missing fields and the empty selectors of the booking form, with keyboard use and access. They complement the automated tests in [us-04-automated-tests.md](us-04-automated-tests.md) with checks that need human judgement: whether the messages explain what is wrong and what to do, and whether the form can be used without a mouse.

## Run

| | |
| --- | --- |
| Date | 2026-12-01 |
| Tester | Cecília Galvão |
| Application version | `main` at `4e3081b` (after #79), built locally with Docker Compose |
| Browser and version | Google Chrome 158.0.8127.38 |
| Operating system | Windows 11 Pro 25H2, build 26200.9974 |
| Screen | 1920 × 1080 at 150 % scaling (1280 × 720 effective), one monitor |
| Test data | Seeded development accounts `dev.administrator`, `dev.doctor` and `dev.receptionist`; a doctor profile for `dev.doctor` and two synthetic patients created during the run |

Result values: **Pass**, or **Fail** with a link to the defect issue.

## Preparation

1. Start a stack **without data** and seed the accounts ([running-locally.md](../development/running-locally.md)):

   ```bash
   docker compose down -v
   docker compose up -d --build
   docker compose run --rm app python -m app.seed
   ```

2. Open <http://localhost:8000/login>. The password of the development accounts is `SEED_PASSWORD` from `.env`.

## A. Empty selectors

Run these first, while there is no patient and no doctor.

| ID | Check | Steps | Expected result | Result |
| --- | --- | --- | --- | --- |
| A1 | No patients and no doctors | Log in as `dev.receptionist`, open **Appointments**, then **Book an appointment**. | Two notices: "There are no active patients. Register a patient first." and "There are no active doctors. An administrator registers doctors and their availability."; the patient and doctor lists contain only their placeholder; no availability list. | Pass |
| A2 | Link to register a patient | In the first notice, click **Register a patient**. | The patient registration form opens. | Pass |

## Preparation of the data

3. As `dev.receptionist`, register two patients: **Ana Teste Manual** and **Bruno Teste Manual** (any date of birth).
4. Log out, log in as `dev.administrator`, open **Doctors**, **Register a doctor**: account `dev.doctor`, name **Dr Teste Manual**, any specialisation, availability **Monday 08:00–12:00**. Log out.

## B. Missing fields

As `dev.receptionist`, open **Appointments**, **Book an appointment**.

| ID | Check | Steps | Expected result | Result |
| --- | --- | --- | --- | --- |
| B1 | Empty form | Submit the empty form. | A red summary lists the patient, the doctor, the date, the start time and the reason; the page title starts with "Error:"; the focus is on the patient list. | Pass |
| B2 | Values kept | Choose Ana and Dr Teste Manual only, and submit. | Only the date, the start time and the reason are listed; Ana and Dr Teste Manual stay selected. | Pass |
| B3 | Wording | Read the messages of B1 and B2. | Each message says what is missing, without technical terms. | Pass |

## C. Conflict and slot messages

Use the next Monday, **2026-12-07**, for every booking below (or the next Monday after the date of the run).

| ID | Check | Steps | Expected result | Result |
| --- | --- | --- | --- | --- |
| C1 | Availability shown | Open "Weekly availability of the doctors" in the form. | "Dr Teste Manual: Monday 08:00–12:00". | Pass |
| C2 | A valid booking | Ana, Dr Teste Manual, Monday 09:00, reason "Follow-up visit". | The appointments area shows "Appointment booked: Ana Teste Manual (P-…) with Dr Teste Manual on Monday, …, from 09:00 to 09:30." | Pass |
| C3 | Conflict | Bruno, Dr Teste Manual, the same Monday 09:00, reason "First visit". | At the start time: "The doctor already has an appointment at this date and time. Choose another time."; Bruno, the date and the reason are kept; nothing is booked. | Pass |
| C4 | Summary link | In the result of C3, click the message in the summary. | The focus moves to the start time. | Pass |
| C5 | Outside the availability | Bruno, the same Monday 12:00. | "The doctor does not work at this time. Choose a time within the doctor's weekly availability." | Pass |
| C6 | Past date | Bruno, the Monday of the current week (or any earlier date), 09:00. | "This date has passed. Choose today or a later date." | Pass |
| C7 | Corrected booking | Bruno, the next Monday 09:30. | The booking is confirmed. | Pass |
| C8 | Wording | Read the messages of C3 to C6. | Each message says what is wrong and what to choose instead. | Pass |

## D. Keyboard, small screen and access

| ID | Check | Steps | Expected result | Result |
| --- | --- | --- | --- | --- |
| D1 | Tab order | Open the form and press Tab repeatedly. | The focus starts on the patient list; then the doctor, the availability list, the date, the start time, the reason, "Book appointment", "Cancel"; every element shows the orange outline. | Pass |
| D2 | Availability with the keyboard | Tab to "Weekly availability of the doctors" and press Enter. | The list opens and closes. | Pass |
| D3 | Small window | Make the browser window narrow (about 320 px wide) or zoom to 400 %. | No horizontal scrolling of the page; a long patient name may be cut in the closed list, and the open list shows it in full. | Pass |
| D4 | Doctor | Log in as `dev.doctor`, open **Appointments**, then <http://localhost:8000/appointments/new>. | The area says it is under construction, without a booking link; the form shows "Access denied". | Pass |

## Summary

17 of 17 checks pass; no defect was found.

- The application's request log of the run confirms the submissions: the booking form opened before any patient or doctor existed (A1) and its link to the patient registration (A2); two rejected bookings for missing fields (B1, B2); the booking of Ana on 2026-12-07 at 09:00 (HTTP 303, C2) and its confirmation; five rejected bookings (C3, C5, C6 and two more invalid attempts); the booking of Bruno at 09:30 (HTTP 303, C7); and, as `dev.doctor`, the appointments area (HTTP 200) and the booking form refused with HTTP 403 (D4). The database held the two scheduled appointments afterwards. The checks of wording, keyboard and the small window (B3, C4, C8, D1–D3) were judged by the tester.
- D4 was first opened with a mistyped address (`/appointments/new:`, HTTP 404) and repeated with the correct one; only the repeated attempt is recorded.
- Before the run, a container of an older version of the application, left running inside the WSL distribution by an earlier Docker engine, still held port 8000 and answered `localhost:8000`, so the area showed its placeholder. It was stopped, and the run was made against the stack built from `4e3081b`. This was an environment problem, not a defect of the application.
- The browser version, the Windows edition, build, resolution and scaling were read from the tester's machine.
