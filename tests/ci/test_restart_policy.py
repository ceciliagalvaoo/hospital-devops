"""Contract tests of the restart policy of NFR-02 (US-25, T-25.3, #153).

The behaviour itself, a crashed application process restarted and healthy again within 30
seconds, is tested against a running stack by T-25.4.
"""

from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
COMPOSE_FILES = {
    "docker-compose.yml": {"app", "db"},
    "deploy/compose.yml": {"app", "db"},
    "deploy/bluegreen.yml": {"blue", "green", "db", "router"},
}
HEALTH = "urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=2)"


def services(name: str) -> dict:
    return yaml.safe_load((ROOT / name).read_text(encoding="utf-8"))["services"]


@pytest.mark.parametrize("name", COMPOSE_FILES)
def test_long_running_services_are_restarted_unless_stopped_on_purpose(name):
    for service in COMPOSE_FILES[name]:
        # unless-stopped also restarts a process that exits with 0, which on-failure would not;
        # a deliberate `docker compose stop` is respected.
        assert services(name)[service].get("restart") == "unless-stopped", f"{name}: {service}"


@pytest.mark.parametrize("name", COMPOSE_FILES)
def test_the_one_off_migration_is_never_restarted(name):
    # Restarting it would run the migrations again and again, or hide a failed one.
    assert "restart" not in services(name)["migrate"]


@pytest.mark.parametrize("name", COMPOSE_FILES)
def test_the_application_reports_when_it_is_healthy_again(name):
    for service in COMPOSE_FILES[name] - {"db", "router"}:
        check = services(name)[service]["healthcheck"]
        assert HEALTH in " ".join(check["test"]), f"{name}: {service}"
        # The first check runs two seconds after a start: "healthy again" is seen quickly.
        assert check["interval"] == "2s"


def test_grafana_is_not_restarted_while_it_refuses_to_start():
    # Without a real administrator password Grafana exits on purpose (#355); a restart policy
    # would only repeat the refusal in a loop.
    assert "restart" not in services("docker-compose.yml")["grafana"]
