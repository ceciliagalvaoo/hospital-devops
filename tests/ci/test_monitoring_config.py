"""Contract tests of the monitoring profile (US-26): Prometheus and cAdvisor (#158) and Grafana
with its provisioned dashboard (#159) in docker-compose.yml, and their configuration files.
They start nothing; the checks against the running stack are T-26.4 (#160)."""

import json
import os
import re
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
MONITORING = ("prometheus", "cadvisor", "grafana")
# NFR-07: the dashboard refreshes at least every 30 seconds, so every target is scraped faster.
MAX_SCRAPE_SECONDS = 30


@pytest.fixture(scope="module")
def services() -> dict:
    compose = yaml.safe_load((ROOT / "docker-compose.yml").read_text(encoding="utf-8"))
    return compose["services"]


@pytest.fixture(scope="module")
def prometheus() -> dict:
    return yaml.safe_load((ROOT / "monitoring" / "prometheus.yml").read_text(encoding="utf-8"))


def seconds(duration: str) -> int:
    match = re.fullmatch(r"(\d+)([sm])", duration)
    assert match, f"unexpected duration {duration!r}"
    return int(match[1]) * (60 if match[2] == "m" else 1)


def test_monitoring_runs_only_in_its_profile(services):
    for name in MONITORING:
        assert services[name]["profiles"] == ["monitoring"]
    assert "profiles" not in services["app"]


def test_monitoring_images_are_pinned_to_a_version(services):
    for name in MONITORING:
        image = services[name]["image"]
        assert re.search(r":v?\d+\.\d+\.\d+$", image), image


def test_only_prometheus_and_grafana_are_published_and_only_on_the_loopback_interface(services):
    assert services["prometheus"]["ports"] == ["127.0.0.1:${PROMETHEUS_PORT:-9090}:9090"]
    assert services["grafana"]["ports"] == ["127.0.0.1:${GRAFANA_PORT:-3000}:3000"]
    assert "ports" not in services["cadvisor"]
    assert services["app"]["ports"] == ["${APP_PORT:-8000}:8000"]


def test_prometheus_reads_its_configuration_read_only(services):
    volumes = services["prometheus"]["volumes"]

    assert "./monitoring/prometheus.yml:/etc/prometheus/prometheus.yml:ro" in volumes


def test_cadvisor_reads_the_host_read_only(services):
    volumes = services["cadvisor"]["volumes"]

    assert volumes
    assert all(volume.endswith(":ro") for volume in volumes)


def test_cadvisor_keeps_only_the_compose_labels_of_containers(services):
    command = services["cadvisor"]["command"]

    assert "--store_container_labels=false" in command
    assert (
        "--whitelisted_container_labels=com.docker.compose.project,com.docker.compose.service"
        in command
    )


def test_prometheus_scrapes_the_application_and_cadvisor(prometheus):
    targets = {
        job["job_name"]: [t for config in job["static_configs"] for t in config["targets"]]
        for job in prometheus["scrape_configs"]
    }

    assert targets["hospital-app"] == ["app:9100"]
    assert targets["cadvisor"] == ["cadvisor:8080"]


def test_every_target_is_scraped_more_often_than_the_dashboard_refreshes(prometheus):
    default = prometheus["global"]["scrape_interval"]
    for job in prometheus["scrape_configs"]:
        assert seconds(job.get("scrape_interval", default)) < MAX_SCRAPE_SECONDS


def test_the_documented_ports_match_the_example_settings():
    settings = (ROOT / ".env.example").read_text(encoding="utf-8")

    assert "PROMETHEUS_PORT=9090" in settings
    assert "GRAFANA_PORT=3000" in settings
    assert "GRAFANA_ADMIN_PASSWORD=" in settings


GRAFANA = ROOT / "monitoring" / "grafana"
# The panels of the first criterion of US-26 and the unit each one must display.
REQUIRED_PANELS = {
    "Request rate by route": "reqps",
    "Error rate": "reqps",
    "Response time": "s",
    "Container CPU": "short",
    "Container memory": "bytes",
}


@pytest.fixture(scope="module")
def dashboard() -> dict:
    return json.loads((GRAFANA / "dashboards" / "hospital.json").read_text(encoding="utf-8"))


def all_expressions(dashboard: dict) -> list[str]:
    return [target["expr"] for panel in dashboard["panels"] for target in panel["targets"]]


def test_grafana_lets_visitors_only_view(services):
    environment = services["grafana"]["environment"]

    assert environment["GF_AUTH_ANONYMOUS_ENABLED"] == "true"
    assert environment["GF_AUTH_ANONYMOUS_ORG_ROLE"] == "Viewer"
    assert environment["GF_SECURITY_ADMIN_PASSWORD"] == "${GRAFANA_ADMIN_PASSWORD:-}"


def test_grafana_sends_nothing_out_and_installs_no_plugin(services):
    environment = services["grafana"]["environment"]

    assert environment["GF_ANALYTICS_REPORTING_ENABLED"] == "false"
    assert environment["GF_ANALYTICS_CHECK_FOR_UPDATES"] == "false"
    assert environment["GF_PLUGINS_PREINSTALL_DISABLED"] == "true"


def test_grafana_reads_its_provisioning_and_dashboards_read_only(services):
    volumes = services["grafana"]["volumes"]

    assert "./monitoring/grafana/provisioning:/etc/grafana/provisioning:ro" in volumes
    assert "./monitoring/grafana/dashboards:/var/lib/grafana/dashboards:ro" in volumes


def test_the_data_source_is_the_prometheus_of_the_stack():
    provisioning = yaml.safe_load(
        (GRAFANA / "provisioning" / "datasources" / "prometheus.yml").read_text(encoding="utf-8")
    )
    (source,) = provisioning["datasources"]

    assert source["uid"] == "prometheus"
    assert source["url"] == "http://prometheus:9090"


def test_the_dashboard_cannot_be_changed_from_the_browser(dashboard):
    provisioning = yaml.safe_load(
        (GRAFANA / "provisioning" / "dashboards" / "hospital.yml").read_text(encoding="utf-8")
    )
    (provider,) = provisioning["providers"]

    assert provider["allowUiUpdates"] is False
    assert provider["options"]["path"] == "/var/lib/grafana/dashboards"
    assert dashboard["editable"] is False


def test_the_dashboard_refreshes_at_least_every_30_seconds(dashboard):
    assert seconds(dashboard["refresh"]) <= MAX_SCRAPE_SECONDS
    assert all(
        seconds(option) <= MAX_SCRAPE_SECONDS
        for option in dashboard["timepicker"]["refresh_intervals"]
    )


def test_the_dashboard_shows_requests_errors_response_times_cpu_and_memory(dashboard):
    units = {
        panel["title"]: panel["fieldConfig"]["defaults"]["unit"] for panel in dashboard["panels"]
    }

    for title, unit in REQUIRED_PANELS.items():
        assert units.get(title) == unit, title


def test_every_panel_queries_the_provisioned_data_source(dashboard):
    for panel in dashboard["panels"]:
        assert panel["datasource"]["uid"] == "prometheus"
        assert all(target["datasource"]["uid"] == "prometheus" for target in panel["targets"])


def test_the_dashboard_uses_only_the_collected_metrics(dashboard):
    names = set()
    for expression in all_expressions(dashboard):
        names.update(re.findall(r"\b(http_request\w*|container_\w+)\b", expression))

    assert names <= {
        "http_requests_total",
        "http_request_duration_seconds_bucket",
        "http_request_duration_seconds_count",
        "container_cpu_usage_seconds_total",
        "container_memory_working_set_bytes",
        "container_label_com_docker_compose_service",
        "container_label_com_docker_compose_project",
    }


def test_error_queries_show_zero_instead_of_no_data(dashboard):
    error_queries = [e for e in all_expressions(dashboard) if 'status=~"5..' in e]

    assert error_queries
    assert all("or vector(0)" in expression for expression in error_queries)


def grafana_start_check(services: dict) -> str:
    """The shell command of Grafana's entry point, with Compose's $$ escape undone and the start
    of Grafana itself replaced by a successful exit."""
    shell, flag, command = services["grafana"]["entrypoint"]
    assert (shell, flag) == ("/bin/sh", "-c")
    assert command.endswith("exec /run.sh")
    return command.replace("$$", "$").replace("exec /run.sh", "exit 0")


@pytest.mark.parametrize(
    ("password", "starts"),
    [("", False), ("admin", False), ("a-real-password", True), ("administrator", True)],
)
def test_grafana_refuses_to_start_without_a_real_administrator_password(services, password, starts):
    """#355: without GRAFANA_ADMIN_PASSWORD, Grafana accepted admin/admin."""
    result = subprocess.run(
        ["sh", "-c", grafana_start_check(services)],
        env={**os.environ, "GF_SECURITY_ADMIN_PASSWORD": password},
        capture_output=True,
        text=True,
        check=False,
    )

    assert (result.returncode == 0) is starts
    if not starts:
        assert "Set GRAFANA_ADMIN_PASSWORD in .env" in result.stderr
