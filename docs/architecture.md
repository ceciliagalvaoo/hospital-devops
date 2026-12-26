# Architecture

This document describes the architecture **as implemented**, at the end of Sprint 2 (2026-11-28, `main` at `43ce741`). [tooling.md](tooling.md) §6 describes the planned architecture; this document is updated by the review of every sprint (#188, #190, #192), so it always matches the code.

## 1. Overview

The application is a single FastAPI service with server-rendered Jinja2 pages and a PostgreSQL database, packaged as one container image. Docker Compose runs it locally with the database and a one-off migration step; GitHub Actions checks every pull request and publishes the image to GitHub Container Registry (GHCR) from `main`. The published image is deployed with the scripts of `deploy/`: to `test` and `prod` environments on the developer's machine (regular and blue-green, behind nginx) and to an ephemeral environment on the runner after every publication ([deployment.md](deployment.md)); there is no hosted production server ([tooling.md](tooling.md) §3).

```mermaid
flowchart LR
    browser["Browser<br/>(staff member)"] -- "HTTP: pages, forms" --> app
    client["API client<br/>(curl, tests)"] -- "HTTP: JSON" --> app

    subgraph compose["Docker Compose (docker-compose.yml)"]
        app["app<br/>FastAPI + Uvicorn<br/>image hospital-devops"]
        migrate["migrate<br/>alembic upgrade head<br/>(same image, runs once)"]
        db[("db<br/>PostgreSQL 17<br/>volume db-data")]
    end

    migrate -- "schema" --> db
    app -- "SQLAlchemy / psycopg" --> db
    migrate -. "completes before app starts" .-> app

    subgraph github["GitHub"]
        ci["Actions: CI workflow"]
        ghcr[("GHCR<br/>ghcr.io/ceciliagalvaoo/hospital-devops")]
    end
    ci -- "Publish: push image" --> ghcr
    ghcr -- "docker pull" --> compose
```

| Service (`docker-compose.yml`) | Image | Role |
| --- | --- | --- |
| `db` | `postgres:17-alpine` | Database, with the named volume `db-data` and a `pg_isready` health check |
| `migrate` | the application image | Runs `alembic upgrade head` once after `db` is healthy; `app` starts only if it exits successfully |
| `app` | the application image | Runs Uvicorn on port 8000 as the unprivileged user UID 10001; serves its metrics on port 9100 (`METRICS_PORT`), which is not published |
| `prometheus` | `prom/prometheus:v3.17.0` | Collects the application's and the containers' metrics every 15 seconds, on `127.0.0.1:9090`, in the `monitoring` profile only ([monitoring.md](monitoring.md)) |
| `cadvisor` | `ghcr.io/google/cadvisor:v0.61.1` | CPU and memory of the containers, read-only access to the host, not published, in the `monitoring` profile only |
| `grafana` | `grafana/grafana:13.4.0` | The provisioned dashboard of US-26, on `127.0.0.1:3000`, view-only without a login, in the `monitoring` profile only |
| `test-db` | `postgres:17-alpine` | Isolated test database on `127.0.0.1:5433`, in the `test` profile only, on `tmpfs` |

The image is a multi-stage build (`Dockerfile`, `docs/docker-build.md`): a build stage installs the pinned runtime dependencies into a virtual environment without pip, and the runtime stage contains only that environment, `app/`, `migrations/` and `alembic.ini`.

## 2. Modules

| Path | Responsibility |
| --- | --- |
| `app/main.py` | Creates the FastAPI application: application-wide CSRF dependency, static files, routers, and the error handler that renders pages for browsers and JSON for API clients |
| `app/routes/health.py` | `GET /health`: HTTP 200 with a working database, HTTP 503 otherwise |
| `app/routes/auth.py` | JSON API: `POST /auth/login`, `POST /auth/logout`, `GET /auth/me`, `GET /auth/csrf` |
| `app/routes/pages.py` | Pages: `/login`, `/logout` and `/`. The navigation of each role comes from `app/navigation.py`; since #122 every area has its own page module, so the generated placeholder pages were removed |
| `app/routes/patients.py`, `app/routes/patient_pages.py` | Patients (US-03, US-09, US-10, US-17): JSON API under `/api/patients` and the pages under `/patients` (registration, search, record, contact edit, deactivation confirmation) |
| `app/routes/doctors.py`, `app/routes/doctor_pages.py` | Doctors (US-02, US-13, US-16): JSON API under `/api/doctors` and the pages under `/doctors` (list, registration, profile, edit, deactivation confirmation) |
| `app/routes/appointments.py`, `app/routes/appointment_pages.py` | Appointments (US-04, US-05, US-11, US-12): JSON API under `/api/appointments` (booking, the appointments each account may see, updating, cancellation) and the pages under `/appointments` (area, booking form, edit form, cancellation confirmation) |
| `app/routes/record_pages.py` | Medical records pages for doctors: the patient's record under `/records/patients/<id>` (US-06) and the patient's medical history under `/records/patients/<id>/history` (US-08), the area page `/records` with the export action, and the CSV export of the doctor's consultations, downloaded from `/records/export.csv` (US-18, `app/export.py`) |
| `app/routes/consultation_pages.py` | Consultation pages for doctors (US-07): the consultation form under `/appointments/<id>/consultation` and the completion confirmation in the appointment list |
| `app/routes/staff.py`, `app/routes/staff_pages.py` | Staff accounts (US-14, US-15): JSON API under `/api/staff` and the pages under `/staff` (list, creation, deactivation confirmation) |
| `app/patients.py`, `app/doctors.py`, `app/accounts.py`, `app/appointments.py`, `app/consultations.py`, `app/medical_history.py`, `app/export.py` | Business rules of each area, shared by its JSON API and its pages: validation that reports every invalid field at once (`Invalid*` errors with a message per field), registration, search, updates, account creation and deactivation, doctor and patient deactivation, and the CSV export of a doctor's consultations |
| `app/access.py` | Reusable dependencies: `CurrentAccount` (HTTP 401) and `require_roles(...)` (HTTP 403) |
| `app/auth.py` | Credential check, server-side session creation, lookup and deletion, session cookie helpers |
| `app/csrf.py` | CSRF token issue and check, applied to every state-changing request |
| `app/navigation.py` | The areas of the application and the roles that may open them (RBAC matrix, [requirements.md](requirements.md) §2.2) |
| `app/templating.py` | Renders Jinja2 pages with the CSRF token, the logged-in account and its navigation |
| `app/metrics.py` | Request metrics (US-26): middleware that counts and times every request by method, route template and status code, and the metrics server on `METRICS_PORT` |
| `app/security.py` | bcrypt hashing and verification (cost factor 12, at most 72 bytes) |
| `app/models/` | SQLAlchemy models: `StaffAccount`, `StaffSession`, `Role`, `Patient`, `Doctor`, `AvailabilityRange`, `Specialisation`, `Weekday`, `Appointment`, `AppointmentStatus` |
| `app/db.py` | Engine from `DATABASE_URL`, per-request database session, naming convention of constraints, database availability check |
| `app/seed.py` | Development-only command that creates one account per role |
| `app/demo_data.py` | Development-only command that loads the synthetic demo dataset of US-25: 20 staff accounts, 600 patients and twelve weeks of appointments with their records |
| `app/templates/`, `app/static/` | Page templates, with shared form macros (`_form.html`, `_availability.html`), and the stylesheet |
| `migrations/` | Alembic environment and revisions `0001` (baseline), `0002` (staff accounts), `0003` (staff sessions), `0004` (patients), `0005` (doctors and availability), `0006` (appointments), `0007` (medical records), `0008` (who cancelled an appointment and when) |
| `scripts/image_metadata.py` | Computes the version label and the image tags of a CI publication |
| `scripts/loadtest.py` | The authenticated load-test scenarios of US-25: virtual users of each role sign in with the demo accounts and time every page request |
| `tests/` | Unit, integration, end-to-end, container smoke, published-image and CI contract tests (§6) |

Dependencies point inwards: routes use the rules modules, `access`, `auth`, `csrf` and `templating`; these use the models and `db`; the models use `security`. The API and the page of the same action call the same rules function, so both channels accept and refuse the same data; the acceptance tests run every case through both. The only import between routes is the shared login error message, which `pages.py` takes from `routes/auth.py`.

## 3. Data model

```mermaid
erDiagram
    staff_accounts ||--o{ staff_sessions : "has"
    staff_accounts ||--o| doctors : "has a profile"
    doctors ||--o{ doctor_availability : "works"
    patients ||--o{ appointments : "has"
    doctors ||--o{ appointments : "attends"
    appointments ||--o| medical_records : "is recorded in"
    staff_accounts ||--o{ appointments : "cancels"
    staff_accounts {
        integer id PK
        varchar_64 login UK "unique"
        varchar_60 password_hash "bcrypt hash, never plain text"
        varchar_20 role "receptionist | doctor | administrator (check constraint)"
        boolean is_active "default true"
        timestamptz created_at "default now()"
    }
    staff_sessions {
        integer id PK
        varchar_64 token_hash UK "SHA-256 of the cookie token"
        integer staff_account_id FK "on delete cascade, indexed"
        timestamptz created_at "default now()"
        timestamptz expires_at "created_at + 8 hours"
    }
    patients {
        integer id PK "shown as record number P-000042"
        varchar_120 full_name "required, not blank (check constraint)"
        date date_of_birth "required"
        varchar_32 phone "optional"
        varchar_254 email "optional"
        boolean is_active "default true; deactivated, never deleted"
        timestamptz created_at "default now()"
    }
    doctors {
        integer id PK
        integer staff_account_id FK,UK "a doctor account; on delete restrict"
        varchar_120 full_name "required, not blank (check constraint)"
        varchar_40 specialisation "fixed list (check constraint)"
        boolean is_active "default true; deactivated, never deleted"
        timestamptz created_at "default now()"
    }
    doctor_availability {
        integer id PK
        integer doctor_id FK "on delete cascade, indexed"
        smallint weekday "0 = Monday ... 6 = Sunday"
        time start_time
        time end_time "after start_time (check constraint)"
    }
    appointments {
        integer id PK
        integer patient_id FK "on delete restrict, indexed"
        integer doctor_id FK "on delete restrict, indexed"
        date appointment_date "hospital's local date"
        time start_time "local time on the half hour (check constraint)"
        varchar_200 reason "required, administrative only (check constraint)"
        varchar_20 status "scheduled | completed | cancelled (check constraint)"
        timestamptz created_at "default now()"
        timestamptz cancelled_at "only when cancelled (check constraint)"
        integer cancelled_by_id FK "staff account, only when cancelled, on delete restrict, indexed"
    }
    medical_records {
        integer id PK
        integer appointment_id FK "unique: one record per appointment; on delete restrict"
        integer patient_id FK "the appointment's patient (composite key), indexed"
        integer doctor_id FK "the appointment's doctor (composite key), indexed"
        date visit_date "from the appointment's date to today (rule of #110)"
        varchar_200 diagnosis "required, not blank (check constraint)"
        varchar_4000 notes "required, not blank (check constraint)"
        timestamptz created_at "default now()"
    }
```

- **Staff accounts** are the only users; patients are data, not users ([requirements.md](requirements.md) §2.1). The role is stored as text with a check constraint (`native_enum=False`), so new roles need no PostgreSQL enum migration. Logins are stored and compared in lower case (decided in the Sprint 2 planning, #15). Administrators create accounts (US-14) and deactivate them (US-15); an account is never deleted, and an administrator cannot deactivate its own account, so at least one active administrator remains.
- **Patients** hold administrative data only, never clinical notes. Only the name and the date of birth are required (US-03); the contact details are an optional phone and e-mail. The identifier used by staff and by patient search (US-09) is the **record number** `P-` followed by the id with six digits, derived from the id assigned by the database, so it is unique, never changes and needs no column; no national document number is collected (data minimisation). Both choices were made by the Product Owner on 2026-11-18 (#31). Patients are deactivated instead of deleted, so their history remains (US-17).
- **Doctors** are profiles of staff accounts with the doctor role, at most one per account, so a doctor logs in with that account; the account cannot be deleted while it has a profile. The specialisation comes from a fixed list in `app/models/doctor.py`, and the availability is a set of **weekly ranges** (weekday, start and end time) that repeat every week and are removed with the profile; the database rejects malformed ranges, and the registration and update rules (#56, #62) also require ranges on a 30-minute grid that do not overlap on the same day. An update replaces the name, the specialisation and the ranges; the profile stays linked to its account (US-13). Choosing an existing doctor account, the fixed list and weekly ranges were decided by the Product Owner on 2026-11-26 (#55). Doctors are deactivated instead of deleted, so their appointments remain (US-16).
- **Appointments** (US-04) book one 30-minute slot of a doctor for a patient, on the hospital's local date and time, the same clock as the weekly availability, so no time-zone conversion is needed. The reason is required and administrative, never clinical. A partial unique index on doctor, date and start time, for scheduled appointments only, refuses a second booking of a slot even when two bookings arrive at the same time; a cancelled or completed appointment no longer holds its slot (US-12). Appointments are never deleted, and patients and doctors with appointments cannot be deleted. The fixed length, the local date and time and the required reason were decided by the Product Owner on 2026-12-01 (#74). Cancelling (US-12, #93) is for receptionists and administrators: it keeps the appointment with the status `cancelled`, who cancelled it and when, and releases its slot. Any scheduled appointment can be cancelled, also one whose time has passed without a consultation; completed and cancelled ones cannot (Product Owner decisions of 2026-12-09). One `UPDATE … WHERE status = 'scheduled'` changes the status, and recording a consultation locks the appointment row first, so a cancellation and a consultation of the same appointment cannot both succeed. Updating (US-11, #88) is for receptionists and administrators too: it changes the doctor, date, time and reason of a scheduled appointment, never its patient, under the rules of a booking; a slot left unchanged is not checked again. The update locks the appointment row like a consultation, and the partial unique index refuses a new slot taken at the same moment.
- **Doctor-patient relationship** (US-06): a doctor opens a patient's record only with a scheduled or completed appointment with that patient; a cancelled appointment does not count (Product Owner decision of 2026-12-02, #104). The check runs on the server for every request, and a doctor receives HTTP 403 also for an unknown patient id.
- **Medical records** (US-07) hold the clinical outcome of one consultation: the visit date, the diagnosis and the notes, all required, recorded by the appointment's doctor when completing it. There is at most one record per appointment. Its patient and doctor are stored for reading a patient's history (US-08), and a composite foreign key to the appointment's `(id, patient_id, doctor_id)` makes the database refuse a record whose patient or doctor differs from the appointment's. A record is never edited or deleted, and an appointment with a record cannot be deleted. Required notes, the visit date between the appointment's date and today, and records that are never changed were decided by the Product Owner on 2026-12-09 (#109). Clinical data lives only in this table: patients and appointments stay administrative. Recording a consultation (`app/consultations.py`, #110) locks the appointment row, checks that it is scheduled and belongs to the doctor, then saves the record and the status `completed` in one transaction: two submissions cannot both succeed, and a failure saves neither. A patient's medical history (US-08, `app/medical_history.py`, #116) is read only by a doctor with a scheduled or completed appointment with the patient, the rule of US-06; it holds every record of the patient, also those of other doctors with the author of each, oldest visit first, as decided by the Product Owner on 2026-12-09. Receptionists and administrators never read it.
- **Sessions** are stored server-side, so logout and deactivation take effect immediately: deactivating an account deletes its sessions, and a session of an inactive account is rejected in any case. Only a hash of the random cookie token is stored; a database leak does not reveal usable tokens.
- **Migrations** are the only way to change the schema. Constraint names follow a fixed naming convention (`pk_`, `uq_`, `ck_`, `fk_`, `ix_` in `app/db.py`), so migrations are reviewable and reversible. A test compares the models with the migrations (`alembic check` equivalent) and every revision is applied and rolled back in the test database.

## 4. Request flow

Every request passes the CSRF dependency first; protected routes then declare their access requirement as dependencies.

```mermaid
sequenceDiagram
    autonumber
    actor B as Browser
    participant C as csrf_protect (app-wide)
    participant A as CurrentAccount / require_roles
    participant S as Sessions (staff_sessions)
    participant R as Route
    participant H as Error handler

    B->>C: POST /logout (cookie hospital_session, form csrf_token)
    alt unsafe method and (cross-origin or token missing or wrong)
        C-->>H: HTTP 403
    end
    C->>A: continue
    A->>S: look up SHA-256(cookie token)
    alt no session, expired session or inactive account
        A-->>H: HTTP 401
    else role not permitted (require_roles)
        A-->>H: HTTP 403
    end
    A->>R: StaffAccount
    R-->>B: page, JSON or redirect
    H-->>B: browser: login page (401) or error page (403/404)<br/>API client: JSON {"detail": ...}
```

1. **CSRF** (`app/csrf.py`): for `POST`, `PUT`, `PATCH` and `DELETE`, the request is refused with HTTP 403 when its `Origin` is another site (or `Sec-Fetch-Site: cross-site`), or when the token in the form field `csrf_token` or the header `X-CSRF-Token` is missing or wrong. The token is an HMAC, with a key generated at start-up, of the session cookie, or of the pre-session cookie `hospital_csrf` before login; it changes with every login. Safe methods are not checked and never change state.
2. **Authentication** (`CurrentAccount`): the `hospital_session` cookie (`HttpOnly`, `SameSite=Lax`, eight hours, `Secure` when `SESSION_COOKIE_SECURE=true`) is hashed and looked up; expired sessions and sessions of inactive accounts are deleted and the request receives HTTP 401.
3. **Authorisation** (`require_roles`): the route's allowed roles come from the RBAC matrix ([requirements.md](requirements.md) §2.2); other roles receive HTTP 403. Authentication is always checked first, so a request without a session never receives 403.
4. **Responses** (`app/main.py`): browsers (`Accept: text/html`) receive the login page with HTTP 401 or an error page titled by the reason with HTTP 403/404; other clients receive the JSON error. The status codes are the same for both (NFR-04). Every response except the static files carries `Cache-Control: no-store`, so the browser keeps no copy of a page with account data (#222).
5. **Forms**: invalid data returns HTTP 422, from the API as `{"detail", "errors"}` with a message per field, and from the pages as the form with the submitted values, an error summary and the messages next to the fields. A valid page submission redirects (Post/Redirect/Get), so a reload never submits twice.

Login (`POST /login` or `/auth/login`) checks the password with bcrypt, also for unknown logins against a dummy hash, so response times do not reveal which logins exist; wrong passwords, unknown logins and inactive accounts receive the same message. A successful login replaces the browser's previous session.

## 5. Delivery

```mermaid
flowchart LR
    pr["Pull request"] --> checks
    push["Push to main<br/>(merged pull request)"] --> checks
    tag["Version tag vX.Y.Z or vX.Y.Z-rc.N"] --> promote
    subgraph checks["Required checks"]
        lint["Lint<br/>Ruff"]
        version["Version"] --> build["Build"]
        build --> unit["Unit tests"]
        build --> integration["Integration tests<br/>PostgreSQL"]
        unit --> coverage["Coverage<br/>gate 100 %"]
        integration --> coverage
        container["Container<br/>build + smoke tests"] --> e2e["E2E<br/>Playwright against<br/>the container"]
    end
    checks -- "pull request: merge allowed<br/>when all pass and branch up to date" --> merge["Merge commit<br/>into main"]
    checks -- "main and all passed" --> publish["Publish<br/>push the tested image<br/>sha + dev names"]
    publish --> verify["Verify image<br/>anonymous pull + checks"]
    verify --> deploytest["Deploy to test<br/>deploy.yml"]
    promote["Release workflow: Promote<br/>add rc or release names<br/>(production needs approval)"] -- "sha-commit image" --> ghcr[("GHCR")]
    promote --> deployrel["Deploy with deploy.yml<br/>rc to test, release to production<br/>(approval)"]
    promote --> ghrelease["GitHub Release<br/>notes + deployment bundle"]
    publish --> ghcr
```

- **Pull requests** run `Version`, `Lint`, `Build`, `Unit tests`, `Integration tests`, `Coverage`, `E2E` and `Container`, each a script of `ci/` that runs the same way locally ([pipeline.md](pipeline.md), the guide to the pipeline), which are required checks of the ruleset on `main`, together with an up-to-date branch and merge commits only (`docs/development/branching-strategy.md` §3 and §7). Failed end-to-end tests keep screenshots, videos and traces as the `playwright-results` artifact.
- **Pushes to `main`** run the same checks; `Container` builds the image once and runs the smoke tests and the black-box journeys against it (#217), and `Publish` loads that tested image from the workflow artifact, without building, and pushes it as `sha-<commit>`, `X.Y.Z-dev.N` and `dev` (one digest). **Version tags** run the release workflow, which never builds: it promotes the tested image of the tagged commit to `X.Y.Z-rc.N` and `rc`, or, after the approval of the `production` environment, to `X.Y.Z`, `X.Y` and `latest`, deploys it with `deploy.yml`, and creates the GitHub Release with the deployment bundle (`compose.yml`, `deploy-regular.sh`, `lib.sh`, `env.example`) for deploying a version on any machine (`docs/docker-build.md`, "Versioning and image tags"; `docs/versioning.md`).
- **Verify image** then pulls the `sha-<commit>` tag without credentials, starts it with PostgreSQL and checks health, the login page, the non-root user and the labels.
- **Deploy to test** deploys that published image with the reusable workflow `deploy.yml` (Lab 10, #312), which runs the scripts of `deploy/` (a regular deployment and a blue-green deployment under traffic), verifies the deployment and, on a GitHub-hosted runner, removes the environment afterwards. A release candidate is deployed to `test` and a release to `production` by the same workflow, from the release workflow (#291, #312); the environments and strategies are described in `docs/deployment.md`.

## 6. Tests

| Layer | Location | Runs | What it covers |
| --- | --- | --- | --- |
| Unit | `tests/test_*.py` | `ci/test.sh unit`, `Unit tests` job | hashing, health route, image tag computation, patient, doctor, account and booking rules |
| Integration | `tests/integration/` | `ci/test.sh integration`, `Integration tests` job | models, migrations, sessions, 401/403, CSRF, the APIs and pages, and the acceptance tests of each story (`test_usNN_*.py`) through both channels, against an isolated PostgreSQL database inside a rolled-back transaction per test |
| CI contract | `tests/ci/` | `ci/test.sh unit`, `Unit tests` job | the workflow rules that the required checks and the publication rely on |
| End-to-end | `tests/e2e/` | `ci/test.sh e2e`, `E2E` job, against the container of the image built for the commit (`BASE_URL`, #310) | login, navigation and logout per role, and one workflow per story (registration, search, updates, accounts, booking, the doctor's appointments and patients, consultations, the medical history, cancellation and rebooking, rescheduling, the deactivation of doctors and patients, the CSV download, denied roles), in headless Chromium; the `ui_smoke` subset also in Firefox (#379) |
| Container smoke | `tests/smoke/` | `ci/test.sh smoke`, `Container` job | the Compose stack built from the Dockerfile, black-box journeys over HTTP against the image that is published (#217), the monitoring stack: requests counted by Prometheus, the container metrics and the Grafana dashboard (#160),, the load test of NFR-01 with 20 users on the demo dataset (#152) and the crash and recovery test of NFR-02 (#154) |
| Published image | `tests/published/` | `ci/test.sh published`, `Verify image` job | the image pulled from GHCR |

The `Coverage` job fails below 100 % line and branch coverage of `app/`, combined over the unit and integration tests (`.coveragerc`, #216, #309). The tests hash passwords with bcrypt cost 4 instead of the application's 12, except the tests that check the cost and the end-to-end tests (`tests/conftest.py`, #313). The test plan is [test-plan.md](test-plan.md); manual checks and the map of tests per story are in `docs/test-records/`.

## 7. Configuration

| Variable | Used by | Purpose |
| --- | --- | --- |
| `DATABASE_URL` | application, Alembic | PostgreSQL connection (`postgresql+psycopg://...`), set by Compose from `POSTGRES_*` |
| `SESSION_COOKIE_SECURE` | application | Marks the session and CSRF cookies `Secure`; must be `true` behind HTTPS |
| `APP_ENV`, `SEED_PASSWORD` | application, `app.seed` | With `APP_ENV=development` the application serves the API documentation (`/docs`, `/redoc`, `/openapi.json`) and the seed may run, with a password; otherwise neither is available |
| `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `APP_PORT`, `TEST_DB_PORT`, `PROMETHEUS_PORT`, `GRAFANA_PORT`, `GRAFANA_ADMIN_PASSWORD` | Compose | Database credentials and host ports (`.env`, documented in `.env.example`) |
| `CSRF_SECRET` | application | Key of the CSRF tokens, at least 32 characters; required by the blue-green deployment, whose two environments must accept each other's tokens; without it, each process uses a random key (#290). The deployments of the pipeline read it from the environment secret of `test` or `production`, a different value in each (#311) |
| `HOSPITAL_TIMEZONE` | application | The hospital's time zone (IANA name, default `Europe/Zagreb`, decided by the Product Owner on 2026-12-01): it decides which appointment slots have passed; appointment dates and times are stored as local times |
| `METRICS_PORT` | application | Port of the metrics server (US-26), `9100` in the image; not set, as in the tests or a local `uvicorn`, no metrics server runs |
| `TEST_DATABASE_URL` | tests | Test database; defaults to the `test-db` service |

No secret is stored in the repository or the image. Without `CSRF_SECRET` the CSRF key is generated at start-up. The checks of a pull request use no secret; publishing uses the workflow's `GITHUB_TOKEN`, and the deployments use the environment secrets ([pipeline.md](pipeline.md) §7).

## 8. Design decisions

| Decision | Reason | Where |
| --- | --- | --- |
| Single FastAPI service with server-rendered pages | Keeps the interface in the application, without a separate frontend build | [tooling.md](tooling.md) §1, §6 |
| Non-root runtime user, multi-stage image without pip, pinned base image | Smaller attack surface and reproducible builds | #133 (PR #170), #181 (PR #182) |
| Migrations as a one-off Compose service that gates the application | The application never starts on an outdated schema | #135 (PR #172) |
| Isolated test database with a transaction per test | Integration tests cannot touch development data and do not affect each other | #138 (PR #174) |
| bcrypt with cost 12 and a 72-byte limit | NFR-03; refuses passwords bcrypt would silently truncate | #5 (PR #178) |
| Server-side sessions with hashed tokens | Immediate logout and deactivation; no usable token in the database | #7 (PR #180) |
| 401/403 as reusable dependencies, authentication before roles | Routes declare access instead of checking it; consistent status codes (NFR-04) | #8 (PR #194) |
| Session-bound HMAC CSRF token plus `Origin` check, applied app-wide | Protects login and every new form by default, without a configured secret | #13 (PR #198) |
| One navigation table per role, placeholder area pages | Links and access checks cannot diverge; login per role and denied access can be demonstrated before the areas exist | #9 (PR #199) |
| Browser error pages titled by reason, JSON for API clients | Clear messages for people, unchanged status codes for clients | #9 (PR #199), #204 (PR #206) |
| Eight required checks (every pull-request job), up-to-date branch, merge commits only | Failed checks block merging (NFR-06), and a skipped job cannot pass as success; history shows each task's branch | #141 (PR #208), #143 (PR #210), #309 (PR #329) |
| Publication only from `main` and release tags, with commit-SHA tags and labels | Every image traceable to its commit; pull requests never publish (NFR-05, NFR-08) | #146 (PR #211), #147 (PR #212), #149 (PR #214) |
| Published image verified by an anonymous pull | Proves that the delivered artifact works and is publicly available | #148 (PR #213) |
| `Cache-Control: no-store` on every non-static response | After logout, the Back button cannot show a page with account data | #222 (PR #231) |
| API documentation only with `APP_ENV=development` | The published image does not expose the API description | #225 (PR #232) |
| Build once, test and publish the same image, promote it to rc and release without rebuilding | The released artifact is the one that passed the checks | #228 (PR #234), #217 (PR #260) |
| Coverage gate of 100 % of lines and branches | Untested code cannot be merged | #216 (PR #238) |
| One rules module per area, shared by the JSON API and the pages | Both channels apply the same rules; every invalid field is reported at once | #32 (PR #241), #56 (PR #255), #15 (PR #262) |
| Record number derived from the patient id | Unique and stable without an extra column; no national document number (data minimisation) | #31 (PR #240) |
| Logins in lower case | `Dev.Doctor` and `dev.doctor` are the same account (Sprint 1 review feedback) | #15 (PR #262) |
| Doctor availability as weekly ranges on a 30-minute grid, no overlap on the same day | Simple to edit, and ready for appointment slots | #55 (PR #254), #56 (PR #255) |
| Deactivation keeps the account and deletes its sessions; no self-deactivation | Records stay intact, access ends at once, and an active administrator always remains | #20 (PR #270) |
| Fixed 30-minute appointments on the hospital's local date and time, and a partial unique index on doctor, date and time for scheduled appointments | No time-zone conversion against the weekly availability; the database refuses a double booking even when two arrive at once, and a cancelled or completed appointment releases its slot | #74 (PR #283), #76 (PR #286) |
| Access to a patient's record and history only through a scheduled or completed appointment with the doctor | Doctor-specific access derived from the work itself, checked on the server for every request | #104 (PR #305), #116 (PR #321) |
| A consultation record and the status `completed` saved in one transaction with the appointment row locked; records never changed | One record per appointment, no half-saved consultation, and a clinical record that cannot be rewritten | #109 (PR #315), #110 (PR #316) |
| Cancellation by one conditional `UPDATE … WHERE status = 'scheduled'`, keeping who cancelled and when | The appointment and its history stay, and a concurrent consultation and cancellation cannot both succeed | #93 (PR #325), #95 (PR #327) |
| The pipeline's commands as scripts of `ci/`, the workflows only order them | A failing job is reproduced locally with the same command | #309 (PR #329) |
| One reusable deployment workflow for every environment, with environment secrets and a runner chosen by a variable | `test` and `production` differ only in configuration and approval; moving the deployments to a server is a setting | #311 (PR #332), #312 (PR #333) |
| Request metrics labelled by the route template, on a separate port that is not published | No patient identifier or other user input becomes a label, the number of series stays bounded, and the public port serves no metrics | #157 |
| Prometheus and cAdvisor in a Compose profile, with only Prometheus published, on the loopback interface | The development stack and the deployments stay as they were, and no monitoring endpoint without a login is reachable from the network | #158 |
| Updating an appointment checks a new slot like a booking, but not a slot left unchanged; the patient cannot be changed; only scheduled appointments can be updated, with the row locked | The appointment never conflicts with itself, and a doctor's availability change applies to new and moved slots only, as decided for US-13, so the reason of an existing appointment can still be corrected. Another patient would be another appointment: it is booked, and this one cancelled. A completed appointment has its consultation, and a cancelled one has released its slot. The lock keeps an update from overwriting a consultation or cancellation saved at the same moment | #88 |
| Deactivating a doctor changes only the profile's status: scheduled appointments are not cancelled and the doctor's staff account stays active | The patients' appointments are not cancelled behind the reception's back: cancelling or moving them is a reception decision (US-12), and the doctor can still complete the ones already booked. Booking already accepts only active doctors, so new appointments stop at once. Signing in is controlled by the account, deactivated separately (US-15) | #67 |
| Deactivating a patient changes only the record's status, like a doctor: the scheduled appointments are not cancelled and the medical records stay readable | The appointments already booked are cancelled or kept by the reception, case by case (US-12), with the same reasoning as for doctors (#67); the history must remain for the doctors who treated the patient (US-06, US-08). Booking already accepts only active patients, so new appointments stop at once | #48 |
| Restart policy `unless-stopped` on the application, its database and the blue-green router, in every Compose file, with a readiness check of `/health` every 2 seconds on the application; none on `migrate`, the monitoring services and `test-db` | NFR-02: when the application process exits, for any reason and with any exit code, Docker starts the container again, and the health check shows when it serves requests again (about 7 seconds on the developer's machine). `on-failure` was not chosen, because it ignores an exit with code 0. A deliberate `docker compose stop` is respected. `docker kill` counts as a deliberate stop too, so a crash is simulated by killing the process itself. The one-off migration must run once, and Grafana's refusal to start (#355) must not loop. Plain Docker does not restart a container that is only *unhealthy*: the process must exit | #153 |
| Grafana's data source and dashboard provisioned from read-only files, view-only for visitors, and no start without a real administrator password | Every stack has the same dashboard, changes are reviewed in pull requests, and only the administrator changes settings; Grafana's default `admin`/`admin` is never accepted | #159, #355 |
| The CSV export holds one row per consultation the doctor recorded, never the records of other doctors, and leaves out the patient's phone and e-mail; values that begin with `=`, `+`, `-`, `@`, a tab or a carriage return, also after spaces, get a leading quote. The file is UTF-8 with a byte order mark, downloaded as `consultations-<date>.csv` with the hospital's date | Decision of the Product Owner for US-18 (2026-12-20): the doctor takes their own clinical work out of the application with the least clinical and personal data; the quote stops a spreadsheet from running a formula from a patient's name or a note (CSV injection); without the byte order mark, spreadsheets on Windows misread accented names | #121, #122 |

## 9. Not yet implemented

Every required user story is implemented. These optional stories of the backlog were not selected in the four sprints:

- Reactivation of a deactivated staff account: US-27 (#275).
- Filters of the appointment calendar, the medical records and the staff accounts (US-19 #97, US-20 #125, US-21 #24), the calendar of a doctor (US-28, #338) and an addendum to a medical record (US-29, #343).

The Sprint 4 review (`docs/sprints/sprint-4.md` §4.3) found two more, not yet written as stories: pagination of the appointment list, which shows every appointment in one page, and the reactivation of doctor profiles and patient records.
