"""Checks of the running monitoring stack (US-26, #160): the stack is started with the profile
monitoring, requests are sent to the application, and Prometheus and Grafana must show them.

Synthetic data only: the identifier and the name sent in paths are invented, and the tests check
that neither ever becomes a label (third criterion of US-26).
"""

import base64
import json
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request

import pytest

from tests.compose_stack import ComposeStack
from tests.smoke.conftest import image_setup

pytestmark = pytest.mark.smoke

# Prometheus scrapes every 15 seconds (monitoring/prometheus.yml): a change must be visible
# within two scrapes and a margin.
SCRAPE_WAIT_SECONDS = 45
STARTUP_WAIT_SECONDS = 180
TARGETS = {"hospital-app", "cadvisor", "prometheus"}
SYNTHETIC_ID = "424242"
SYNTHETIC_NAME = "Synthetic-Patient-Name"
GRAFANA_ADMIN = ("admin", "change-me-grafana")  # the value of .env.example
# Refusing takes a second; Grafana that starts instead would run until it is stopped.
REFUSAL_SECONDS = 60


def get_json(url: str, auth: tuple[str, str] | None = None, body: dict | None = None) -> dict:
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(url, data=data)
    if data is not None:
        request.add_header("Content-Type", "application/json")
    if auth is not None:
        token = base64.b64encode(":".join(auth).encode()).decode()
        request.add_header("Authorization", f"Basic {token}")
    with urllib.request.urlopen(request, timeout=10) as response:
        return json.load(response)


def wait_for(check, seconds: float, what: str):
    """Call check() until it returns a true value, and return that value."""
    deadline = time.monotonic() + seconds
    last_error = None
    while time.monotonic() < deadline:
        try:
            result = check()
            if result:
                return result
        except (urllib.error.URLError, ConnectionError, KeyError, ValueError) as error:
            last_error = error
        time.sleep(2)
    pytest.fail(f"timed out after {seconds} s waiting for {what} (last error: {last_error})")


class Monitoring:
    """The Prometheus and Grafana of one stack."""

    def __init__(self, stack: ComposeStack) -> None:
        self.stack = stack
        self.prometheus = f"http://127.0.0.1:{stack.prometheus_port}/api/v1"
        self.grafana = f"http://127.0.0.1:{stack.grafana_port}"

    def query(self, expression: str) -> list[dict]:
        url = f"{self.prometheus}/query?" + urllib.parse.urlencode({"query": expression})
        return get_json(url)["data"]["result"]

    def value(self, expression: str) -> float:
        result = self.query(expression)
        return float(result[0]["value"][1]) if result else 0.0

    def targets(self) -> dict[str, str]:
        active = get_json(f"{self.prometheus}/targets")["data"]["activeTargets"]
        return {target["labels"]["job"]: target["health"] for target in active}

    def requests(self, route: str, status: str) -> float:
        return self.value(f'sum(http_requests_total{{route="{route}",status="{status}"}})')

    def send_and_wait(self, path: str, route: str, status: str, count: int = 5) -> None:
        """Send count requests to path and wait until Prometheus counted them for route."""
        before = self.requests(route, status)
        for _ in range(count):
            assert self.stack.get(path)[0] == int(status)
        wait_for(
            lambda: self.requests(route, status) >= before + count,
            SCRAPE_WAIT_SECONDS,
            f"{count} more requests of {route} with status {status} in Prometheus",
        )


@pytest.fixture(scope="module")
def monitoring(tmp_path_factory):
    extra_files, source = image_setup()
    stack = ComposeStack(
        tmp_path_factory.mktemp("env"), extra_files, source, profiles=("monitoring",)
    )
    try:
        result = stack.up(check=False)
        if result.returncode != 0:
            pytest.fail(f"docker compose up failed:\n{result.stderr}\n{stack.logs()}")
        observed = Monitoring(stack)
        wait_for(
            lambda: observed.targets() == dict.fromkeys(TARGETS, "up"),
            STARTUP_WAIT_SECONDS,
            "every Prometheus target to be up",
        )
        yield observed
    finally:
        stack.down()


def test_prometheus_scrapes_the_application_cadvisor_and_itself(monitoring):
    assert monitoring.targets() == dict.fromkeys(TARGETS, "up")


def test_requests_update_the_application_metrics(monitoring):
    monitoring.send_and_wait("/health", "/health", "200")

    durations = monitoring.value('sum(http_request_duration_seconds_count{route="/health"})')
    assert durations >= 5


def test_refused_and_unknown_requests_are_counted_with_their_status(monitoring):
    monitoring.send_and_wait(f"/api/patients/{SYNTHETIC_ID}", "/api/patients/{patient_id}", "401")
    monitoring.send_and_wait(f"/patients/{SYNTHETIC_NAME}/notes", "unmatched", "404")


def test_no_identifier_or_name_becomes_a_label(monitoring):
    monitoring.send_and_wait(f"/api/patients/{SYNTHETIC_ID}", "/api/patients/{patient_id}", "401")

    series = get_json(
        f"{monitoring.prometheus}/series?"
        + urllib.parse.urlencode({"match[]": '{__name__=~"http_.*"}'})
    )["data"]
    values = {value for labels in series for value in labels.values()}
    assert values
    assert not any(SYNTHETIC_ID in value or SYNTHETIC_NAME in value for value in values)


@pytest.mark.parametrize(
    "metric", ["container_cpu_usage_seconds_total", "container_memory_working_set_bytes"]
)
def test_cpu_and_memory_of_the_application_and_database_are_collected(monitoring, metric):
    project = monitoring.stack.project
    expression = (
        f"sum by (container_label_com_docker_compose_service) ({metric}{{"
        f'container_label_com_docker_compose_project="{project}"}})'
    )

    def services():
        found = {
            item["metric"].get("container_label_com_docker_compose_service")
            for item in monitoring.query(expression)
        }
        return found if {"app", "db"} <= found else None

    wait_for(services, SCRAPE_WAIT_SECONDS, f"{metric} of app and db")


def test_grafana_serves_the_provisioned_dashboard_to_visitors(monitoring):
    def dashboard():
        return get_json(f"{monitoring.grafana}/api/dashboards/uid/hospital-overview")

    loaded = wait_for(dashboard, STARTUP_WAIT_SECONDS, "Grafana and its dashboard")

    assert loaded["meta"]["provisioned"] is True
    assert loaded["meta"]["canSave"] is False
    assert loaded["dashboard"]["refresh"] == "30s"


def test_grafana_reads_the_request_metrics_from_prometheus(monitoring):
    monitoring.send_and_wait("/health", "/health", "200")
    now = int(time.time() * 1000)
    body = {
        "from": str(now - 15 * 60 * 1000),
        "to": str(now),
        "queries": [
            {
                "refId": "A",
                "datasource": {"uid": "prometheus"},
                "expr": 'sum(http_requests_total{route="/health"})',
                "instant": True,
            }
        ],
    }

    result = get_json(f"{monitoring.grafana}/api/ds/query", auth=GRAFANA_ADMIN, body=body)

    frame = result["results"]["A"]["frames"][0]
    assert frame["data"]["values"][1][-1] >= 5


@pytest.mark.parametrize("password", ["", "admin"])
def test_grafana_does_not_start_with_the_default_administrator_password(monitoring, password):
    """#355: the image's own start, without a real password, would accept admin/admin. When the
    check is missing, Grafana keeps running instead of exiting: the run is then stopped after
    REFUSAL_SECONDS and removed, and the test fails."""
    name = f"{monitoring.stack.project}-grafana-refusal"
    try:
        result = monitoring.stack.compose(
            "run",
            "--rm",
            "--no-deps",
            "-T",
            "--name",
            name,
            "-e",
            f"GF_SECURITY_ADMIN_PASSWORD={password}",
            "grafana",
            check=False,
            timeout=REFUSAL_SECONDS,
        )
    except subprocess.TimeoutExpired:
        pytest.fail(f"Grafana kept running with the password {password!r} instead of refusing")
    finally:
        subprocess.run(["docker", "rm", "--force", name], capture_output=True, check=False)

    assert result.returncode == 1
    assert "Set GRAFANA_ADMIN_PASSWORD in .env" in result.stderr + result.stdout
