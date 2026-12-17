# Running locally

The application requires Python 3.12 or later. Commands are run from the repository root.

**Install** the application and test dependencies in a virtual environment:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1      # Linux/macOS: source .venv/bin/activate
pip install -r requirements-dev.txt
```

`requirements.txt` holds the runtime dependencies; `requirements-dev.txt` adds the test tools.

**Run** the application:

```bash
uvicorn app.main:app --reload
```

The health endpoint is available at <http://127.0.0.1:8000/health>. It returns HTTP 200 and `{"status": "ok", "database": "ok"}` when the PostgreSQL database configured in `DATABASE_URL` is reachable, and HTTP 503 and `{"status": "error", "database": "unavailable"}` otherwise. Without a database, run the complete stack with Docker Compose as described below. The interactive API documentation (`/docs`, `/redoc` and `/openapi.json`) is served only when `APP_ENV=development`, as set in `.env.example`, for example at <http://127.0.0.1:8000/docs>. Without that setting, including in the published image, these paths return HTTP 404, so the endpoints are not listed to anonymous visitors (#225).

**Run in a container** (requires Docker):

```bash
docker build -t hospital-devops .
docker run --rm -p 8000:8000 hospital-devops
```

The image is a multi-stage build based on `python:3.13.18-slim`: a build stage installs the runtime dependencies from `requirements.txt` into a virtual environment, and the runtime stage contains only that environment and the application files, runs as the unprivileged user `app` (UID 10001) and carries the `org.opencontainers.image.*` labels. The health endpoint is available at the same address as above; without a database it reports HTTP 503. Build arguments, tagging, the stage structure, measurements and the choice of base image are documented in [docs/docker-build.md](../docker-build.md).

**Run with PostgreSQL** using Docker Compose:

```powershell
Copy-Item .env.example .env       # Linux/macOS: cp .env.example .env
docker compose up --build
```

Compose starts PostgreSQL 17, applies pending database migrations through the one-off `migrate` service and then starts the application. Migrations run only after the database health check passes, and the application starts only after the migrations finish successfully. Both services receive the connection settings through `DATABASE_URL`. Settings are read from `.env`, which is ignored by Git; Compose stops with an error if a required setting is missing. Database data is kept in the named volume `db-data`, so it survives `docker compose down`. To also remove the data, run `docker compose down -v`.

**Restart policy** (NFR-02, #153): `app` and `db` have `restart: unless-stopped`. If the application process stops (a crash, an out-of-memory kill, an exit), Docker starts the container again within about a second, and `docker compose ps` shows it `healthy` again when `/health` answers, about 7 seconds later. A container stopped with `docker compose stop` stays stopped, but one that was running when Docker Desktop or the computer restarted is started again with Docker; use `docker compose down` to stop the stack for good. The `migrate` service runs once and is never restarted.

**Run with monitoring**: `docker compose --profile monitoring up -d --build` also starts Prometheus, on <http://127.0.0.1:9090>, cAdvisor and Grafana, whose dashboard is at <http://127.0.0.1:3000>; see [monitoring.md](../monitoring.md).

**Seed development accounts** for the three roles after the stack is running:

```bash
docker compose run --rm app python -m app.seed
```

The command creates the active accounts `dev.receptionist`, `dev.doctor` and `dev.administrator`, all with the password from `SEED_PASSWORD` in `.env`. Running it again leaves existing accounts and their passwords unchanged. It is development-only: it refuses to run unless `APP_ENV=development` (Compose defaults to `production` when the setting is missing) and refuses to run without `SEED_PASSWORD`. If your `.env` was created before these settings existed, add `APP_ENV`, `SEED_PASSWORD` and `SESSION_COOKIE_SECURE` from `.env.example`.

**Load the demo dataset** (US-25), the synthetic clinic that the performance requirement NFR-01 is measured against:

```bash
docker compose run --rm app python -m app.demo_data
```

It adds 20 staff accounts (`demo.reception.01` to `04`, `demo.doctor.01` to `15`, each with a doctor profile available on weekdays from 08:00 to 17:00, and `demo.admin.01`), all with the password `SEED_PASSWORD`, 600 patients, and eight appointments a day for each doctor over twelve weeks: the eight weeks before the current one, as completed (with their consultation records), cancelled or not recorded, and the current and three following weeks, as scheduled or cancelled. About 7,200 appointments and 4,400 records. Every name, contact detail and clinical text is invented (e-mail addresses under `example.org`). The same day gives the same rows; dates are relative to the day of loading, so the appointments ahead stay in the future. Running it again changes nothing. Like the seed, it is development-only and needs `SEED_PASSWORD`. Remove it with `docker compose down -v`.

**Run the load-test scenarios** against the running stack, from the development environment (they need `httpx2` from `requirements-dev.txt`):

```bash
python scripts/loadtest.py --base-url http://127.0.0.1:8000 --password "$SEED_PASSWORD" --users 20 --duration 60
```

Each virtual user signs in with its own demo account and repeats the pages of its role, with a mean pause of one second (`--think`) between pages: a receptionist opens the home page, searches for a surname, opens a patient, the appointments and the booking form; a doctor the home page, the appointments, the record and the history of one of their patients; the administrator the doctors, a doctor's profile and the staff accounts. The ids are read from the links of the pages. Each page request is timed to the last byte of the response; the report gives the share within two seconds, the 50th and 95th percentiles and each page's figures by route template (`--json` also writes every sample). The sign-in is timed apart, as it is not a page. The test that asserts NFR-01 with these scenarios is T-25.2 (#152).

**Use the application in a browser** at <http://127.0.0.1:8000/login> after seeding the development accounts. The pages are server-rendered with Jinja2 (`app/templates/`, styles in `app/static/`):

| Page | Behaviour |
| --- | --- |
| `/login` | Login form. Valid credentials redirect to the home page; wrong passwords, unknown logins and inactive accounts see the same message with HTTP 401. |
| `/` | Home page with the logged-in account, its role and the areas of that role. |
| `/patients` | Patients area (US-09), for receptionists and administrators: a link to register a patient and the search by name or record number. Results list the record number, the name (linked to the record), the date of birth and the status (an inactive patient's row greyed out with an "Inactive" label, US-17), ordered by name, at most 50 with a notice when there are more; a search without matches shows an empty-state message with a link to register the patient; an empty or one-character query shows its message next to the field with HTTP 422. On small screens the table scrolls inside its own keyboard-focusable region. |
| `/doctors` | Doctors area (US-02), for administrators: a link to register a doctor and the list of doctors, ordered by name, with the specialisation, the staff account and the status, each name linked to the profile, and a "Deactivate" link for each active doctor (US-16). An inactive doctor's row is greyed out and its status shows an "Inactive" label. |
| `/doctors/new` | Doctor registration form: a staff account chosen from the active doctor accounts without a profile (a notice says when there is none), the full name, the specialisation from the list and six rows of weekly availability (weekday, start, end). Invalid data returns the form with HTTP 422, the entered values, the error summary and a message at each invalid field or row; saving redirects to the profile with "Doctor registered and linked to the account …". Each availability row states the half-hour rule under its time fields (#280). The time fields show 24-hour or AM/PM times according to the browser and the operating system's language; the application always receives `HH:MM`. |
| `/doctors/<id>` | The doctor's profile: specialisation, staff account, status and the weekly availability ordered by day and time, with a link to edit the details and, while the doctor is active, "Deactivate doctor". An inactive doctor has an "Inactive" label next to the name and the notice "This doctor is inactive: new appointments with them are refused." |
| `/doctors/<id>/deactivate` | Deactivation confirmation (US-16), for administrators: the doctor, what deactivation does (new appointments refused and the doctor no longer offered when booking; the profile, availability, appointments and records kept; the staff account still active) and how many scheduled appointments the doctor has from today, which stay booked, with a link to Appointments to cancel or move them. "Deactivate doctor" deactivates and opens the profile with "… deactivated. New appointments with them are refused; the appointments already booked are kept."; Cancel returns to the profile. Opening it changes nothing; an inactive doctor is explained without the button. |
| `/doctors/<id>/edit` | Doctor-edit form (US-13): the full name, the specialisation and the weekly availability, filled in with the current values (at least six rows, or one per range when there are more); the staff account is shown but cannot be changed. Errors are shown as in registration and nothing is saved; a valid change opens the profile with "Doctor details saved." |
| `/staff` | Staff accounts area (US-14), for administrators: a link to create an account and the list of accounts ordered by login, with the role, the status and a "Deactivate" link for each other active account (US-15); after creation, the new account is highlighted with "Account … created with the role …", and after a deactivation with "Account … deactivated. It can no longer log in." |
| `/staff/new` | Account creation form: login (stored in lower case), role, password and the password repeated. Invalid data returns the form with HTTP 422, the login and role kept, the error summary and the field messages; the passwords are never sent back. The password fields ask the browser for a new password instead of filling in a saved one. |
| `/staff/<id>/deactivate` | Deactivation confirmation (US-15): what deactivation does, a "Deactivate account" button and Cancel. Opening it changes nothing; confirming deactivates the account and returns to the list. An inactive account is explained without the button; the administrator's own account cannot be deactivated (HTTP 409). |
| `/appointments` | Appointments area, by date and time with every status (US-04, US-05). Doctors see only their own appointments ("Your own appointments: only the patients booked with you."), with the date, the 30-minute slot, the patient, the reason and the status, an empty state, and a notice when their account has no doctor profile. Every list marks an inactive patient "Inactive" next to the record number (US-17). Receptionists and administrators see every appointment with its doctor (an inactive doctor marked "Inactive", US-16, so that their scheduled appointments can be moved), the link to book one and, after a booking, the confirmation "Appointment booked: … with … on …, from … to …" with the new appointment highlighted. |
| `/appointments/new` | Booking form, for receptionists and administrators: the active patients (by name, with the record number) and the active doctors (by name, with the specialisation), the doctors' weekly availability in a collapsible list, the date, the start time on the half hour and the administrative reason. Notices say when there is no active patient or doctor. Invalid data returns the form with HTTP 422, the values kept, the error summary and the field messages; a valid booking opens the appointments area with the confirmation. |
| `/appointments/<id>/cancel` | The cancellation confirmation, for receptionists and administrators (US-12), linked as "Cancel" from each scheduled appointment of the list: the appointment's patient, doctor, date, time, reason and status, what cancelling does, and "Cancel appointment" or "Keep the appointment". Confirming returns to the list with "Appointment cancelled: …", the row highlighted and its status "Cancelled by <login>, <date> <time>" in hospital time. A completed or already cancelled appointment explains why it cannot be cancelled (HTTP 409); doctors receive "Access denied" (HTTP 403). |
| `/records/patients/<id>` | A patient's record for doctors (US-06), opened from the patient's name in their appointment list: the record number, date of birth, contacts and status, and the doctor's own appointments with the patient. Only with a scheduled or completed appointment with the patient; otherwise "Access denied" with HTTP 403, also for an id that does not exist. Receptionists and administrators use `/patients/<id>`. |
| `/records/patients/<id>/history` | A patient's medical history for doctors (US-08), linked as "Read the medical history" from the patient's record: one card per consultation, from the oldest visit to the most recent, by every doctor who recorded one, with the visit date, diagnosis, notes, doctor and when it was recorded (hospital time); "No medical records yet" when there is none. The same access as the patient's record: "Access denied" with HTTP 403 for a doctor without a scheduled or completed appointment with the patient, also for an id that does not exist, and for receptionists and administrators. |
| `/appointments/<id>/consultation` | The consultation form for doctors (US-07), linked as "Record consultation" from their scheduled appointments, from the appointment's date on. It shows the patient and the appointment, and asks for the visit date (prefilled with the appointment's date), the diagnosis and the notes. Completing it records the consultation and returns to the appointment list with a confirmation; the appointment is then completed. Another doctor's appointment answers "Access denied" (HTTP 403), and an appointment that is already completed or cancelled explains why (HTTP 409). |
| `/appointments`, `/records` | Areas of the application. They are placeholders until the stories that deliver them (see the table below), but already enforce the role checks. |
| `/patients/new` | Patient registration form (US-03), for receptionists and administrators. Invalid data returns the form with HTTP 422, the entered values, a summary of the errors linked to the fields and a message next to each invalid field; the focus moves to the first invalid field. A valid patient is saved and the browser is redirected to the record. |
| `/patients/<id>` | The patient's record: record number, date of birth, phone, e-mail and status, with a confirmation after registration or after saving contact details, a link to edit the contact details and, while the patient is active, "Deactivate patient" (US-17). An inactive patient has an "Inactive" label next to the name and the notice "This patient is inactive: new appointments for them are refused." Unknown records return "Page not found" with HTTP 404. |
| `/patients/<id>/deactivate` | Deactivation confirmation (US-17), for receptionists and administrators: the patient and record number, what deactivation does (new appointments refused and the patient no longer offered when booking; the record, contacts, appointments and medical records kept, and still readable by the doctors who treated the patient) and how many scheduled appointments the patient has from today, which stay booked, with a link to Appointments to cancel them. "Deactivate patient" deactivates and opens the record with "The record of … was deactivated. …"; Cancel returns to the record. Opening it changes nothing; an inactive patient is explained without the button. |
| `/patients/<id>/contacts` | Contact-edit form (US-10), for receptionists and administrators, filled in with the current phone and e-mail; an empty field removes that contact. Invalid data returns the form with HTTP 422, the entered values, the error summary and the field messages, with the focus on the first invalid field; saving redirects to the record with "Contact details saved.". |
| Log out button | Ends the session (`POST /logout`) and returns to the login page. |

The navigation shows each role only the areas allowed by the RBAC matrix ([requirements.md](../requirements.md) §2.2); `app/navigation.py` holds this table and is used both for the links and for the access checks of the area pages:

| Area | Receptionist | Doctor | Administrator | Delivered by |
| --- | --- | --- | --- | --- |
| Patients | Yes | No | Yes | US-03, US-09, US-10, US-17 |
| Doctors | No | No | Yes | US-02, US-13, US-16 |
| Appointments | Yes | Yes | Yes | US-04, US-05, US-11, US-12 |
| Medical records | No | Yes | No | US-06, US-07, US-08, US-18 |
| Staff accounts | No | No | Yes | US-14, US-15 |

**Register a patient** through the API (US-03), with the same rules as the `/patients/new` page. Only receptionists and administrators may register patients; doctors receive HTTP 403 and requests without a session HTTP 401:

| Endpoint | Behaviour |
| --- | --- |
| `POST /api/patients` | Form fields `full_name`, `date_of_birth` (`YYYY-MM-DD`), `phone` and `email`. Returns HTTP 201 with the saved patient and its record number (`P-000001`), or HTTP 422 with `{"detail": "Invalid patient data.", "errors": {...}}`, a message for every invalid field. |
| `GET /api/patients?q=…` | Searches patients (US-09) by record number (`P-000042`, `P42` or `42`) or by words of the name: every word must appear in the name, in any order and ignoring case (`silva maria` finds "Maria da Silva"). Returns `{"patients": [...], "more": false}`, ordered by name, at most 50 patients, with `more` set when there are further matches; active and inactive patients are listed. An empty query, or a name query of one character, returns HTTP 422 with the message to show. |
| `POST /api/patients/<id>/contacts` | Replaces the phone and e-mail of a patient (US-10), with the same format rules as registration; a blank field removes that contact. Returns HTTP 200 with the updated patient, HTTP 422 with a message for every invalid field (nothing is changed), and HTTP 404 for an unknown patient. |
| `POST /api/patients/<id>/deactivate` | Deactivates a patient record (US-17), for receptionists and administrators; doctors receive HTTP 403. New appointments for the patient are refused and the patient is no longer offered in the booking form. The record, its number and contacts, every appointment (also the scheduled ones) and the medical records are kept, so the doctors who treated the patient can still read them. Returns HTTP 200 with the record (also when the patient was already inactive) and HTTP 404 for an unknown patient. |
| `POST /api/doctors` | Registers a doctor profile (US-02), for administrators only; receptionists and doctors receive HTTP 403. Form fields `staff_account_id` (an active doctor account without a profile, such as `dev.doctor`), `full_name`, `specialisation` (`general_practice`, `cardiology`, `dermatology`, `gynaecology`, `neurology`, `orthopaedics`, `paediatrics` or `psychiatry`) and the weekly availability as repeated `weekday` (0 = Monday … 6 = Sunday), `start_time` and `end_time` fields, one of each per range. At least one range is required; times are `HH:MM` on the half hour, the end after the start, and ranges of the same day must not overlap (adjacent ranges such as 08:00–12:00 and 12:00–14:00 are allowed). Returns HTTP 201 with the profile, or HTTP 422 with a message per invalid field, where an invalid range is reported by its row (`availability_1` is the first). |
| `POST /api/doctors/<id>` | Updates a doctor (US-13), for administrators only: the form fields `full_name`, `specialisation` and the weekly availability, with the same rules as registration. The new ranges replace the previous ones; the staff account and the status do not change. Returns HTTP 200 with the profile, HTTP 422 with a message per invalid field or range (nothing is changed) and HTTP 404 for an unknown doctor. |
| `POST /api/doctors/<id>/deactivate` | Deactivates a doctor (US-16), for administrators only; receptionists and doctors receive HTTP 403. New appointments with the doctor are refused and the doctor is no longer offered in the booking form. The profile, its availability, every appointment (also the scheduled ones) and the consultation records are kept, and the doctor's staff account stays active, so the doctor can still open and complete the appointments already booked. Returns HTTP 200 with the profile (also when the doctor was already inactive) and HTTP 404 for an unknown doctor. |
| `POST /api/staff` | Creates an active staff account (US-14), for administrators only; receptionists and doctors receive HTTP 403. Form fields `login` (stored in lower case; 3 to 64 letters, digits, dots, hyphens or underscores, not used by another account in any case), `role` (`receptionist`, `doctor` or `administrator`) and `password` (12 characters to 72 bytes; only its bcrypt hash is stored). Returns HTTP 201 with the login, role and status, never the password, or HTTP 422 with a message per invalid field. |
| `POST /api/staff/<id>/deactivate` | Deactivates a staff account (US-15), for administrators only. The account is kept, can no longer log in and its sessions are deleted, so requests through them receive HTTP 401. Returns HTTP 200 with the account (also when it was already inactive), HTTP 409 for the administrator's own account and HTTP 404 for an unknown account. |
| `POST /api/appointments` | Books an appointment (US-04), for receptionists and administrators: the form fields `patient_id`, `doctor_id`, `appointment_date` (`YYYY-MM-DD`), `start_time` (`HH:MM` on the half hour) and `reason`. The appointment takes one 30-minute slot, which must not have passed in the hospital's time zone (`HOSPITAL_TIMEZONE`, default `Europe/Zagreb`), must lie within the doctor's weekly availability and must be free. Returns HTTP 201 with the appointment and the status `scheduled`, HTTP 422 with a message per field (a booked slot: "The doctor already has an appointment at this date and time. Choose another time."), and HTTP 403 for doctors. |
| `GET /api/appointments` | The appointments the account may see, by date and time, with every status (US-05): a doctor only the appointments of their own profile (none without a profile); receptionists and administrators all of them. |
| `GET /api/appointments/<id>` | One appointment. A doctor asking for an appointment of another doctor receives HTTP 403, also through a direct request (docs/requirements.md §2.4); an unknown appointment returns HTTP 404. |
| `POST /api/appointments/<id>/consultation` | Record the consultation of an appointment (US-07), form fields `visit_date` (`YYYY-MM-DD`, from the appointment's date to today), `diagnosis` (up to 200 characters) and `notes` (up to 4000), all required. Saves the medical record and marks the appointment completed in one transaction (HTTP 201). Only the appointment's doctor: HTTP 403 for receptionists, administrators and other doctors, 404 for an unknown appointment, 409 when the appointment is already completed or cancelled, 422 with a message for each invalid field, and nothing is saved. |
| `POST /api/appointments/<id>/cancel` | Cancel an appointment (US-12), for receptionists and administrators; doctors receive HTTP 403. Any scheduled appointment, also one whose time has passed; the appointment is kept with the status `cancelled`, `cancelled_at` and `cancelled_by` (the login), and its slot can be booked again. Returns HTTP 200 with the appointment, 404 for an unknown one and 409 when it is completed or already cancelled. The appointment responses carry `cancelled_at` and `cancelled_by`, empty unless cancelled. |
| `GET /api/patients/<id>` | A patient's record (US-06): record number, name, date of birth, contacts and status. Receptionists and administrators open any record (HTTP 404 when unknown). A doctor opens only the record of a patient with a scheduled or completed appointment with them; otherwise HTTP 403, also for an id that does not exist, so that an altered identifier does not reveal which records exist. |
| `GET /api/patients/<id>/medical-history` | A patient's medical history (US-08), for doctors only: the patient's record and every medical record of the patient, also those written by other doctors, oldest visit first (records of the same day in the order they were saved), each with its visit date, its doctor (id, name, specialisation), diagnosis, notes and when it was saved; an empty list when there is none. A doctor without a scheduled or completed appointment with the patient receives HTTP 403, also for an id that does not exist; receptionists and administrators receive HTTP 403. |

Search does not ignore accents yet: "Cecilia" does not find "Cecília". Ignoring them needs the PostgreSQL `unaccent` extension and is left as a later improvement; until then, search with part of the name that has no accent. The registration rules are in `app/patients.py` and apply to the API and the pages alike: the name (at most 120 characters) and a real date of birth between 1900-01-01 and today are required; the phone (8 to 15 digits, optionally with `+`, spaces, brackets and hyphens) and the e-mail are optional but must be well formed when given. With `curl`, send the fields with `--data-urlencode`, because a plain `-d` turns the `+` of a phone number into a space (the session cookie and the `token` function are those of the login example in [authentication.md](authentication.md)):

```bash
curl -b cookies.txt -c cookies.txt -H "X-CSRF-Token: $(token)" "$URL/api/patients" \
  --data-urlencode "full_name=Synthetic Patient" --data-urlencode date_of_birth=1990-05-17 \
  --data-urlencode "phone=+55 11 90000-0000" --data-urlencode email=patient@example.test
```

Pages keep the status codes of NFR-04: a page opened without a valid session returns the login page with HTTP 401, and an area of another role returns an "Access denied" page with HTTP 403. Requests whose `Accept` header does not include `text/html`, such as `curl` or API clients, still receive the JSON responses described in [authentication.md](authentication.md).
