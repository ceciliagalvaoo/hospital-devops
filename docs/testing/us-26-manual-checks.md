# US-26 manual checks

Manual test cases of T-26.5 (#161): the monitoring dashboard as a maintainer uses it. They complement the automated checks of [monitoring.md](../monitoring.md) §7 with what needs human judgement: whether the dashboard refreshes by itself, whether each panel's unit and labels are readable and correct, and whether a change in the traffic is visible where a maintainer would look for it.

## Run

| | Pass |
| --- | --- |
| Date | 2026-12-16 |
| Tester | Cecília Galvão |
| Application version | `main` at `fe7d067` (after #355), built locally with Docker Compose and the profile `monitoring` |
| Browser and version | Google Chrome 159.0.8154.59 |
| Operating system | Windows 11 Pro 26H2, build 26300.10251, with Docker in WSL2 |
| Screen | 1920 × 1080 at 150 % scaling (1280 × 720 effective), one monitor |
| Test data | Seeded development accounts `dev.administrator`, `dev.doctor` and `dev.receptionist`; one synthetic patient registered during the run |

Result values: **Pass**, or **Fail** with a link to the defect issue.

## Preparation

1. In `.env`, set `GRAFANA_ADMIN_PASSWORD` to a password of your own (not `admin`; see `.env.example`). Without it Grafana refuses to start (#355).
2. Start the stack with monitoring and seed the accounts ([running-locally.md](../development/running-locally.md)):

   ```bash
   docker compose --profile monitoring up -d --build
   docker compose run --rm app python -m app.seed
   docker compose --profile monitoring ps
   ```

   `db`, `app`, `prometheus`, `cadvisor` and `grafana` are running; Grafana may need about a minute before it answers.
3. Open the application at <http://localhost:8000/login> in one tab, and Grafana at <http://127.0.0.1:3000> in another, **without logging in to Grafana**.

## A. Opening and refresh

| ID | Check | Steps | Expected result | Result |
| --- | --- | --- | --- | --- |
| A1 | Opens without a login | Open <http://127.0.0.1:3000>. | The dashboard "Hospital — application and containers" opens directly, without a login page. | Pass |
| A2 | Project selector | Look at **Compose project** at the top left. | `hospital-devops` is selected (the development stack); other Compose projects running on the computer may be listed after it. | Pass |
| A3 | Refresh setting | Look at the refresh button at the top right, and open its menu. | It shows **30s**; the menu offers Off, Auto, 10s, 15s and 30s, nothing more frequent than 10 seconds. | Pass |
| A4 | Refreshes by itself | Without touching anything, watch the time axis of a graph and the "Requests per second" value for one minute. | The graphs move to the right and the values change at least every 30 seconds, without reloading the page. | Pass |
| A5 | Cannot be changed by a visitor | Look for a **Save** or **Edit** button. | There is none; a visitor can only view. | Pass |

## B. Units

Before this section, log in to the application as `dev.receptionist` and open **Patients** and **Appointments** a few times, so that the panels have data.

| ID | Check | Steps | Expected result | Result |
| --- | --- | --- | --- | --- |
| B1 | Request rates | Read "Requests per second", "Request rate by route" and "Error rate". | Values in **req/s**. | Pass |
| B2 | Shares | Read "Error rate (5xx)" and "Requests under 2 seconds". | Values in **%**, between 0% and 100%. | Pass |
| B3 | Response times | Read "Response time, 95th percentile", "Response time" and "Response time by route, 95th percentile". | Values in **ms** (or **s** above one second), small for a local stack (tens of ms). | Pass |
| B4 | CPU | Read "Container CPU". | Plain numbers below 1 for an idle stack: cores, as the panel's description (ⓘ) says. | Pass |
| B5 | Memory | Read "Container memory". | Values in **MiB**, for example about 75 MiB for `app`. | Pass |

## C. Labels

| ID | Check | Steps | Expected result | Result |
| --- | --- | --- | --- | --- |
| C1 | Route names | Read the legend of "Request rate by route". | Route templates such as `/login`, `/patients` and `/appointments`; a page of one patient appears as `/patients/{patient_id:int}`, never with a number. | Pass |
| C2 | No patient data | Read every legend and hover over a few points of each graph. | No patient name, record number, diagnosis or password anywhere; only routes, statuses, `p50`/`p95`/`p99`, `4xx`/`5xx` and service names. | Pass |
| C3 | Service names | Read the legends of "Container CPU" and "Container memory". | `app`, `db`, `prometheus`, `cadvisor` and `grafana`, one line each. | Pass |
| C4 | Titles and descriptions | Read each panel's title, and hover over ⓘ next to it. | Each title says what is shown; each description says how it is measured, in plain words. | Pass |

## D. Changes after generated traffic

Keep the dashboard visible next to the application.

| ID | Check | Steps | Expected result | Result |
| --- | --- | --- | --- | --- |
| D1 | More requests | As `dev.receptionist`, register a synthetic patient (for example **Paciente Monitoramento**) and open Patients, the patient's page and Appointments for about one minute. | Within 30 seconds of the activity, "Requests per second" and the lines of the routes used in "Request rate by route" rise; they fall again after the activity stops. | Pass |
| D2 | Refused accesses | As `dev.receptionist`, open <http://localhost:8000/staff> five times (Access denied). | The **4xx** line of "Error rate" rises; "Error rate (5xx)" stays 0%. | Pass |
| D3 | Server errors | Stop the database: `docker compose stop db`. Reload <http://localhost:8000/health> about ten times (HTTP 503). Then `docker compose start db`. | The **5xx** line of "Error rate" rises and "Error rate (5xx)" turns orange or red; after the database is started again and traffic continues, it returns to green over the next minutes. In "Container CPU" and "Container memory", the line of `db` stops while it is stopped. | Pass |
| D4 | Application CPU | During D1, look at "Container CPU". | The line of `app` rises while requests are made. | Pass |

## E. Administrator access

| ID | Check | Steps | Expected result | Result |
| --- | --- | --- | --- | --- |
| E1 | Default password refused | Click **Sign in**, log in as `admin` with the password `admin`. | Refused: invalid username or password. | Pass |
| E2 | Configured password | Log in as `admin` with `GRAFANA_ADMIN_PASSWORD` from `.env`. | Logged in; the dashboard is still the same and is marked as provisioned (it cannot be saved). | Pass |

## Result

All 20 checks passed; no defect was found in the run. The values seen, confirmed by querying Prometheus during the run:

- **A, B and C:** after about two minutes of use, the dashboard showed 0.94 req/s, a 95th percentile of 47 ms and 100% of requests under 2 seconds; the memory of `app` was about 73 MiB. The page of the registered patient was counted as `/patients/{patient_id:int}`; of the 2,700 series in Prometheus, none contained the patient's name or a record number (C2).
- **D1 and D4:** "Requests per second" rose to 0.94 req/s (`/patients` 0.53, `/appointments` 0.41) and fell to 0.02 after the activity stopped; the CPU of `app` rose from 0.001 to 0.029 cores.
- **D2:** the six refused accesses to `/staff` were counted with status 403; "Error rate (5xx)" stayed 0%.
- **D3:** the ten reloads of `/health` with the database stopped were counted with status 503, and "Error rate (5xx)" rose to 2.68%; it returned to 0% a few minutes after the database was started. In the first attempt the database was stopped for less than one collection interval (15 seconds) and its line had no gap; stopped for one and a half minutes, its CPU and memory lines stopped.
- **E1 and E2:** `admin`/`admin` was refused, and the password of `.env` was accepted.

Notes from the run:

- With the database stopped, one page (`/staff`) answered 500 rather than 503, and was counted as a server error. This is the application's behaviour without a database, not a monitoring fault, and the dashboard showed it as intended.
- The first attempt of E2 was made on the application's login page (port 8000) instead of Grafana's (port 3000), and was refused there. Both pages say "Log in"; Grafana's shows the Grafana logo. [monitoring.md](../monitoring.md) gives both addresses.

Stop the stack afterwards with `docker compose --profile monitoring down` (add `-v` to delete the data).
