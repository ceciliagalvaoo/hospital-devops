# Monitoring

How the running application and its containers are observed (US-26, NFR-07). The application records its own request metrics, cAdvisor records the CPU and memory of the containers, and Prometheus collects both. The dashboard is added by #159.

## 1. Components

| Component | Where | What it provides | Reached at |
| --- | --- | --- | --- |
| Application metrics | `app/metrics.py` (#157) | `http_requests_total` by `method`, `route` and `status`, and `http_request_duration_seconds` (histogram) by `method` and `route` | port 9100 of the `app` container (`METRICS_PORT`), **not published** |
| cAdvisor `v0.61.1` | service `cadvisor` (#158) | CPU, memory, network and file-system use of every container, labelled by the Compose project and service | port 8080 of the container, **not published** |
| Prometheus `v3.17.0` | service `prometheus`, configuration [monitoring/prometheus.yml](../monitoring/prometheus.yml) (#158) | scrapes the application and cAdvisor every 15 seconds and keeps 7 days of data in the volume `prometheus-data` | <http://127.0.0.1:9090> (`PROMETHEUS_PORT`), on the loopback interface only |

Prometheus and cAdvisor belong to the Compose profile `monitoring`, so the development stack, the smoke tests and the deployments of the pipeline start without them.

## 2. Start and stop

```bash
docker compose --profile monitoring up -d --build
docker compose --profile monitoring ps          # db, app, cadvisor and prometheus running
docker compose --profile monitoring down        # add -v to delete the collected data too
```

Prometheus → **Status → Target health** (<http://127.0.0.1:9090/targets>) shows the three targets `hospital-app`, `cadvisor` and `prometheus` as **UP**.

## 3. Queries

The queries the dashboard is built on; they can be tried in the Prometheus page (**Query**):

| What | PromQL |
| --- | --- |
| Requests per second, by route | `sum by (route) (rate(http_requests_total[1m]))` |
| Error rate (share of 5xx responses) | `sum(rate(http_requests_total{status=~"5.."}[1m])) / sum(rate(http_requests_total[1m]))` |
| Response time, 95th percentile | `histogram_quantile(0.95, sum by (le) (rate(http_request_duration_seconds_bucket[1m])))` |
| Share of requests under 2 seconds (NFR-01) | `sum(rate(http_request_duration_seconds_bucket{le="2.0"}[5m])) / sum(rate(http_request_duration_seconds_count[5m]))` |
| CPU of each service, in cores | `sum by (container_label_com_docker_compose_service) (rate(container_cpu_usage_seconds_total{container_label_com_docker_compose_service!=""}[1m]))` |
| Memory of each service | `sum by (container_label_com_docker_compose_service) (container_memory_working_set_bytes{container_label_com_docker_compose_service!=""})` |

## 4. Design choices

- **No patient data in labels.** The `route` label is the route's template, such as `/api/patients/{patient_id}`, never the requested path; unknown paths share the value `unmatched` (#157). cAdvisor keeps only the Compose project and service labels of the containers (`--store_container_labels=false` and `--whitelisted_container_labels`), so no other container label reaches Prometheus.
- **Nothing published that need not be.** The application's metrics and cAdvisor are reachable only on the Compose network. Prometheus is published on `127.0.0.1` only, because it has no login.
- **Scraped every 15 seconds,** half of the 30-second refresh of NFR-07, so every refresh of the dashboard has a new sample.
- **cAdvisor reads the host read-only.** It needs `privileged` and the host's `/sys`, `/var/run`, `/var/lib/docker` and `/dev/disk` to read the containers' cgroups, all mounted read-only. The image comes from `ghcr.io/google/cadvisor`: on 2026-12-16, `gcr.io/cadvisor/cadvisor`, the registry of older guides, had no `v0.61.1`.
- **Pinned versions.** Both images are pinned to a release; a newer version is a reviewed change of `docker-compose.yml`.

## 5. Verification

Recorded on 2026-12-16, with the stack started as an isolated Compose project with the profile:

- the three targets `hospital-app`, `cadvisor` and `prometheus` were **up** in `/api/v1/targets`;
- after five requests to `/health` and five to `/api/patients/1`, `sum by (route, status) (http_requests_total)` returned `/health` 200 = 5 and `/api/patients/{patient_id}` 401 = 5;
- the 95th percentile of the response time was 0.0095 s;
- CPU and memory were returned for the services `app`, `db`, `cadvisor` and `prometheus`;
- `docker port` showed only Prometheus published, on `127.0.0.1`;
- `promtool check config` accepted `monitoring/prometheus.yml`.

The contract tests of the configuration are in `tests/ci/test_monitoring_config.py`; the checks against the running stack follow in #160.
