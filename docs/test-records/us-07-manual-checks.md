# US-07 manual checks

Manual test cases of T-07.6 (#114): the labels of the clinical fields and the validation messages of the consultation form, with the completion, the access of other roles, keyboard use and a small screen. They complement the automated tests in [us-07-automated-tests.md](us-07-automated-tests.md) with checks that need human judgement: whether a doctor understands what each field asks for, and whether each message explains what is wrong and what to do.

## Run

| | Pass |
| --- | --- |
| Date | 2026-12-09 |
| Tester | Cecília Galvão |
| Application version | `main` at `d76d058` (after #113), built locally with Docker Compose |
| Browser and version | Google Chrome 158.0.8127.38 |
| Operating system | Windows 11 Pro 25H2, build 26200.9974 |
| Screen | 1920 × 1080 at 150 % scaling (1280 × 720 effective), one monitor |
| Test data | Seeded development accounts `dev.administrator`, `dev.doctor` and `dev.receptionist`; a doctor profile for `dev.doctor`, one synthetic patient and two appointments created during the run |

Result values: **Pass**, or **Fail** with a link to the defect issue.

## Preparation

1. Start a stack **without data** and seed the accounts ([running-locally.md](../development/running-locally.md)):

   ```bash
   docker compose down -v
   docker compose up -d --build
   docker compose run --rm app python -m app.seed
   ```

2. Open <http://localhost:8000/login>. The password of the development accounts is `SEED_PASSWORD` from `.env`.
3. As `dev.receptionist`, register the patient **Ana Teste Manual** (any date of birth).
4. Log out, log in as `dev.administrator`, open **Doctors**, **Register a doctor**: account `dev.doctor`, name **Dr Teste Manual**, any specialisation, availability on **the weekday of the run, 08:00–23:30**. Log out.
5. As `dev.receptionist`, book two appointments for Ana with Dr Teste Manual, reason "Follow-up visit":
   - **today**, at the next half hour that has not passed (for example 15:30 when it is 15:10);
   - **the same weekday of next week**, 09:00.

   A consultation can be recorded from the appointment's date on, so the appointment of today is the one recorded below. Log out.

## A. Labels of the clinical fields

Log in as `dev.doctor` and open **Appointments**.

| ID | Check | Steps | Expected result | Result |
| --- | --- | --- | --- | --- |
| A1 | Link only where it applies | Look at the two appointments. | Today's appointment shows "Scheduled" and **Record consultation**; next week's shows only "Scheduled". | Pass |
| A2 | The appointment being recorded | Click **Record consultation**. | The page "Record the consultation" shows the patient with the record number, the appointment's weekday, date and time, and the reason. | Pass |
| A3 | Labels and hints | Read the three fields. | "Visit date (required)" with "From the appointment's date to today." and today's date filled in; "Diagnosis (required)" with "Up to 200 characters."; "Notes (required)" with "The findings and the care given, up to 4000 characters.", in a larger box. | Pass |
| A4 | Consequence stated | Read the text above the button. | "Completing the consultation saves this record and marks the appointment completed. The record cannot be changed afterwards." | Pass |
| A5 | Wording | Read A2 to A4 as a doctor would. | Each label says what to enter, with no technical terms; the doctor knows the record cannot be changed before completing it. | Pass |

## B. Validation messages

| ID | Check | Steps | Expected result | Result |
| --- | --- | --- | --- | --- |
| B1 | Empty form | Clear the visit date, leave the diagnosis and the notes empty, and click **Complete consultation**. | A red summary "The consultation was not recorded. Check these fields:" lists "Enter the visit date.", "Enter the diagnosis." and "Enter the notes of the consultation."; each field shows its message; the page title starts with "Error:"; the focus is on the visit date. | Pass |
| B2 | Summary link | In the summary, click "Enter the notes of the consultation.". | The focus moves to the notes. | Pass |
| B3 | Visit date before the appointment | Visit date **yesterday**, diagnosis "Tension-type headache", notes "Headache for two weeks; examination normal.". | Only the visit date is refused: "The visit date cannot be before the appointment's date, <today's date>."; the diagnosis and the notes are kept. | Pass |
| B4 | Visit date in the future | Visit date **tomorrow**. | "The visit date cannot be in the future."; the other fields are kept. | Pass |
| B5 | Only spaces | Visit date today, diagnosis of only spaces. | "Enter the diagnosis." | Pass |
| B6 | Length limits | Paste a text longer than 200 characters into the diagnosis. | The field stops at 200 characters. | Pass |
| B7 | Wording | Read the messages of B1 to B5. | Each message says what is wrong and what to enter instead. | Pass |

## C. Completion

| ID | Check | Steps | Expected result | Result |
| --- | --- | --- | --- | --- |
| C1 | Completing | Visit date today, diagnosis "Tension-type headache", notes "Headache for two weeks; examination normal.", **Complete consultation**. | The appointments area shows "Consultation recorded: Ana Teste Manual (P-…) on <weekday>, <date>. The appointment is completed."; the row is highlighted and shows "Completed" without the link. | Pass |
| C2 | No second record | Open the form's address again, <http://localhost:8000/appointments/1/consultation> (as from a bookmark or the history). | "Consultation already recorded" with "This consultation has already been recorded: the appointment is completed."; the form is not shown and nothing changes. | Pass |
| C3 | Reload | Return to the appointments area and reload the page. | The page reloads without any warning about resending a form. | Pass |

## D. Other roles, keyboard and small screen

| ID | Check | Steps | Expected result | Result |
| --- | --- | --- | --- | --- |
| D1 | Receptionist | Log in as `dev.receptionist`, open **Appointments**, then <http://localhost:8000/appointments/2/consultation> (next week's appointment). | The list has no **Record consultation** link; the address shows "Access denied" with "Your role does not have access to this page.". | Pass |
| D2 | Tab order | As `dev.doctor`, open the form of next week's appointment from its address, <http://localhost:8000/appointments/2/consultation>, and press Tab repeatedly. | The focus moves through the visit date, the diagnosis, the notes, "Complete consultation" and "Cancel", each with the orange outline. Do not submit. | Pass |
| D3 | Small window | Make the window narrow (about 320 px) or zoom to 400 % on the form and on the appointments area. | No horizontal scrolling of the page; the table of appointments scrolls inside its own box. | Pass |

## Summary

19 of 19 checks pass; no defect was found.

- The application's request log of the run confirms the steps: the consultation form of today's appointment opened (A2); four rejected submissions (HTTP 422: B1, B3, B4, B5); the completion (HTTP 303 to the appointments area with the confirmation, C1); the form opened again answered HTTP 409 (C2); as `dev.receptionist`, the appointments area (HTTP 200) and the form refused with HTTP 403 (D1); and, as `dev.doctor`, the form of next week's appointment opened (HTTP 200) without being submitted (D2). The database held afterwards one medical record, for today's appointment, which was completed, while next week's appointment was still scheduled. The checks of labels, wording, keyboard and the small window (A1, A3–A5, B2, B6, B7, C3, D2, D3) were judged by the tester.
- Both appointments were booked at 13:00 (today's, the next free half hour, and next week's) instead of 09:00 for next week's; the times do not affect any check. The diagnosis was entered with a final full stop ("Tension-type headache.").
- D2 and D3 were first reported without a request in the log, the account still being `dev.receptionist`; they were repeated after logging in as `dev.doctor`, and only the repeated attempt is recorded.
- The browser version, the Windows edition, build, resolution and scaling were read from the tester's machine.
