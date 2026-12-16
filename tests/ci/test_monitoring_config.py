"""Contract tests of the monitoring profile (US-26, #158): Prometheus and cAdvisor in
docker-compose.yml and the Prometheus configuration. They start nothing; the checks against the
running stack are T-26.4 (#160)."""

import re
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
MONITORING = ("prometheus", "cadvisor")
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
        assert re.search(r":v\d+\.\d+\.\d+$", image), image


def test_only_prometheus_is_published_and_only_on_the_loopback_interface(services):
    assert services["prometheus"]["ports"] == ["127.0.0.1:${PROMETHEUS_PORT:-9090}:9090"]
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


def test_the_documented_prometheus_port_matches_the_example_settings():
    settings = (ROOT / ".env.example").read_text(encoding="utf-8")

    assert "PROMETHEUS_PORT=9090" in settings
