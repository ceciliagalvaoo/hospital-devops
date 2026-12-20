# Monitoring

How the running application and its containers are observed (US-26, NFR-07). The application records its own request metrics, cAdvisor records the CPU and memory of the containers, Prometheus collects both, and Grafana shows them on one dashboard that refreshes every 30 seconds.

## 1. Components

| Component | Where | What it provides | Reached at |
| --- | --- | --- | --- |
| Application metrics | `app/metrics.py` (#157) | `http_requests_total` by `method`, `route` and `status`, and `http_request_duration_seconds` (histogram) by `method` and `route` | port 9100 of the `app` container (`METRICS_PORT`), **not published** |
| cAdvisor `v0.61.1` | service `cadvisor` (#158) | CPU, memory, network and file-system use of every container, labelled by the Compose project and service | port 8080 of the container, **not published** |
| Grafana `13.4.0` | service `grafana`, provisioning in [monitoring/grafana](../monitoring/grafana/) (#159) | the dashboard **Hospital — application and containers**, its Prometheus data source, both read from files | <http://127.0.0.1:3000> (`GRAFANA_PORT`), on the loopback interface only |
| Prometheus `v3.17.0` | service `prometheus`, configuration [monitoring/prometheus.yml](../monitoring/prometheus.yml) (#158) | scrapes the application and cAdvisor every 15 seconds and keeps 7 days of data in the volume `prometheus-data` | <http://127.0.0.1:9090> (`PROMETHEUS_PORT`), on the loopback interface only |

Prometheus, cAdvisor and Grafana belong to the Compose profile `monitoring`, so the development stack, the smoke tests and the deployments of the pipeline start without them.

## 2. Start and stop

```bash
docker compose --profile monitoring up -d --build
docker compose --profile monitoring ps          # db, app, cadvisor, prometheus and grafana running
docker compose --profile monitoring down        # add -v to delete the collected data too
```

Prometheus → **Status → Target health** (<http://127.0.0.1:9090/targets>) shows the three targets `hospital-app`, `cadvisor` and `prometheus` as **UP**.

Grafana opens on the dashboard at <http://127.0.0.1:3000> without a login: visitors may only view. The administrator account `admin`, with the password `GRAFANA_ADMIN_PASSWORD` of `.env`, may change the settings. Grafana **refuses to start** when that password is missing or is `admin` (#355), and its container exits with "Set GRAFANA_ADMIN_PASSWORD in .env to a password other than admin.": an `.env` created before #159 needs the setting, copied from `.env.example` with a password of its own. Grafana stores the password when its data volume is created, so a later change needs `docker compose --profile monitoring down -v`. The **Compose project** selector at the top chooses the stack whose containers are shown (`hospital-devops` for the development stack); Grafana may need about a minute after its start before it answers.

## 3. Dashboard

![The dashboard with generated traffic](evidence/monitoring/dashboard.png)

| Panel | Shows | Unit |
| --- | --- | --- |
| Requests per second | all requests, over one minute | requests/s |
| Error rate (5xx) | share of 5xx responses over five minutes, 0% when there are none; orange from 1%, red from 5% | % |
| Response time, 95th percentile | over five minutes; orange from 1 s, red from 2 s | seconds |
| Requests under 2 seconds | share over five minutes; green from 95% (NFR-01) | % |
| Request rate by route | requests per second of each route template | requests/s |
| Error rate | requests per second with a 4xx status (refused accesses) and with a 5xx status (server errors) | requests/s |
| Response time | p50, p95 and p99 of all requests | seconds |
| Response time by route, 95th percentile | p95 of each route template | seconds |
| Container CPU | CPU of each service of the selected Compose project | cores |
| Container memory | working-set memory of each service | bytes |

The dashboard refreshes every 30 seconds (NFR-07); the refresh menu offers only 10, 15 and 30 seconds. It is provisioned from [hospital.json](../monitoring/grafana/dashboards/hospital.json) and cannot be saved from the browser: a change is an edit of that file, reviewed in a pull request.

## 4. Queries

The queries the dashboard is built on; they can be tried in the Prometheus page (**Query**):

| What | PromQL |
| --- | --- |
| Requests per second, by route | `sum by (route) (rate(http_requests_total[1m]))` |
| Error rate (share of 5xx responses) | `sum(rate(http_requests_total{status=~"5.."}[1m])) / sum(rate(http_requests_total[1m]))` |
| Response time, 95th percentile | `histogram_quantile(0.95, sum by (le) (rate(http_request_duration_seconds_bucket[1m])))` |
| Share of requests under 2 seconds (NFR-01) | `sum(rate(http_request_duration_seconds_bucket{le="2.0"}[5m])) / sum(rate(http_request_duration_seconds_count[5m]))` |
| CPU of each service, in cores | `sum by (container_label_com_docker_compose_service) (rate(container_cpu_usage_seconds_total{container_label_com_docker_compose_service!=""}[1m]))` |
| Memory of each service | `sum by (container_label_com_docker_compose_service) (container_memory_working_set_bytes{container_label_com_docker_compose_service!=""})` |

## 5. Design choices

- **No patient data in labels.** The `route` label is the route's template, such as `/api/patients/{patient_id}`, never the requested path; unknown paths share the value `unmatched` (#157). cAdvisor keeps only the Compose project and service labels of the containers (`--store_container_labels=false` and `--whitelisted_container_labels`), so no other container label reaches Prometheus.
- **Nothing published that need not be.** The application's metrics and cAdvisor are reachable only on the Compose network. Prometheus, which has no login, and Grafana, which visitors may view without one, are published on `127.0.0.1` only.
- **Grafana as code.** The data source and the dashboard are provisioned from files mounted read-only, so a new stack has the same dashboard and nobody changes it unreviewed. Grafana sends no usage reports, checks for no updates and installs no plugins at start-up (it downloaded plugins until `GF_PLUGINS_PREINSTALL_DISABLED` was set).
- **No default administrator password.** Without `GF_SECURITY_ADMIN_PASSWORD`, Grafana creates the administrator with the password `admin`. The check is in Grafana's entry point rather than a required variable (`${VAR:?}`), because Compose checks required variables for every service, also those of an inactive profile, and the development stack would then need a Grafana password too (#355).
- **Errors shown as 0%, not as "No data".** Without any 5xx response the error query returns no series; `or vector(0)` makes the panels show 0 instead.
- **Scraped every 15 seconds,** half of the 30-second refresh of NFR-07, so every refresh of the dashboard has a new sample.
- **cAdvisor reads the host read-only.** It needs `privileged` and the host's `/sys`, `/var/run`, `/var/lib/docker` and `/dev/disk` to read the containers' cgroups, all mounted read-only. The image comes from `ghcr.io/google/cadvisor`: on 2026-12-16, `gcr.io/cadvisor/cadvisor`, the registry of older guides, had no `v0.61.1`.
- **Pinned versions.** Both images are pinned to a release; a newer version is a reviewed change of `docker-compose.yml`.

## 6. Verification

Recorded on 2026-12-16, with the stack started as an isolated Compose project with the profile. Prometheus and cAdvisor (#158):

- the three targets `hospital-app`, `cadvisor` and `prometheus` were **up** in `/api/v1/targets`;
- after five requests to `/health` and five to `/api/patients/1`, `sum by (route, status) (http_requests_total)` returned `/health` 200 = 5 and `/api/patients/{patient_id}` 401 = 5;
- the 95th percentile of the response time was 0.0095 s;
- CPU and memory were returned for the services `app`, `db`, `cadvisor` and `prometheus`;
- `docker port` showed only Prometheus published, on `127.0.0.1`;
- `promtool check config` accepted `monitoring/prometheus.yml`.

Grafana and the dashboard (#159):

- the dashboard was provisioned (`provisioned: true`), with `refresh` 30s, 10 panels, and `canEdit` and `canSave` false for a visitor; the home page redirected to it;
- a visitor's request to delete the data source and to read the server settings received HTTP 403; the administrator with the password of `.env` read the settings (200) and `admin`/`admin` was refused (403);
- the data source health check reported "Successfully queried the Prometheus API";
- with continuous traffic to `/health`, `/api/patients/7` (401) and `/login`, every query of the 10 panels returned data through Grafana's query API: about 11 requests per second, 3.8 per second per route, the 4xx rate 3.8 per second, the 5xx rate 0, the p95 18 ms, all requests under 2 seconds, and the CPU and memory of `app`, `db`, `cadvisor`, `prometheus` and `grafana`;
- with the database stopped, `/health` answered 503, and the 5xx panels rose to 2.65 per second and 9% over five minutes; the screenshot above was taken after the database was started again.

## 7. Automated checks

| Tests | What they check | Where they run |
| --- | --- | --- |
| `tests/ci/test_monitoring_config.py` (#158, #159, #355) | the configuration: the profile, pinned images, published ports, read-only mounts, the scrape interval, the targets, the Grafana access and its refusal to start without a real administrator password, the provisioning, and the dashboard's refresh, panels, units and queries | `Unit tests` in CI, without Docker |
| `tests/smoke/test_monitoring.py` (#160) | the running stack: the targets up, requests counted by route template and status within 45 s, refused and unknown requests counted, no identifier or name in any label, the CPU and memory of `app` and `db` collected, the dashboard served by Grafana with data from Prometheus, and Grafana not starting with an empty or `admin` password | `Container` in CI (`ci/test.sh smoke`), with the image that is published |

The manual check of the dashboard (refresh, units, labels and the change after generated traffic, #161) is recorded in [us-26-manual-checks.md](test-records/us-26-manual-checks.md): 20 of 20 checks passed on 2026-12-16.
