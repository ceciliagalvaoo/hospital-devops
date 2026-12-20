"""Contract tests of the deployment environment and scripts of Lab 9, Task 7 (#289).

They do not deploy anything: the deployments themselves are recorded in
docs/labs/lab09-delivery/evidence/.
"""

import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
DEPLOY = ROOT / "deploy"
SCRIPTS = sorted(DEPLOY.glob("*.sh"))
IMAGE = (
    "${IMAGE:-ghcr.io/ceciliagalvaoo/hospital-devops}:${VERSION:?Set VERSION to the image version}"
)


@pytest.fixture(scope="module")
def compose() -> dict:
    return yaml.safe_load((DEPLOY / "compose.yml").read_text(encoding="utf-8"))


def test_the_environment_runs_the_published_image_and_builds_nothing(compose):
    services = compose["services"]

    assert services["app"]["image"] == IMAGE
    assert services["migrate"]["image"] == IMAGE
    assert all("build" not in service for service in services.values())


def test_the_application_waits_for_its_migrations_and_has_a_readiness_check(compose):
    app = compose["services"]["app"]

    assert app["depends_on"]["migrate"] == {"condition": "service_completed_successfully"}
    assert app["depends_on"]["db"] == {"condition": "service_healthy"}
    assert "/health" in " ".join(app["healthcheck"]["test"])
    assert app["environment"]["APP_ENV"] == "production"  # no API docs, no seed


def test_each_environment_has_its_own_port_and_data(compose):
    assert compose["services"]["app"]["ports"] == ["${PORT:?Set PORT}:8000"]
    assert "db-data" in compose["volumes"]  # one volume per Compose project
    lib = (DEPLOY / "lib.sh").read_text(encoding="utf-8")
    assert "prod) echo 8100" in lib and "test) echo 8101" in lib


@pytest.mark.parametrize("script", SCRIPTS, ids=lambda path: path.name)
def test_the_scripts_are_valid_bash_and_executable(script):
    bash = shutil.which("bash")
    if bash is None:
        pytest.skip("bash is not available")
    assert subprocess.run([bash, "-n", str(script)], check=False).returncode == 0
    if os.name != "nt":
        assert os.access(script, os.X_OK)


def test_the_regular_deployment_verifies_records_and_rolls_back():
    script = (DEPLOY / "deploy-regular.sh").read_text(encoding="utf-8")

    assert "set -euo pipefail" in script
    assert 'wait_healthy "$container" 60 && smoke' in script
    assert 'echo "$NEW" > "$STATE"' in script  # the deployment record
    assert 'deploy "$PREVIOUS" && verified "$PREVIOUS"' in script  # the rollback
    assert script.rstrip().endswith("exit 1")  # a failed deployment fails the caller


@pytest.fixture(scope="module")
def bluegreen() -> dict:
    return yaml.safe_load((DEPLOY / "bluegreen.yml").read_text(encoding="utf-8"))


def test_blue_and_green_share_one_database_and_the_csrf_key(bluegreen):
    services = bluegreen["services"]

    for color in ("blue", "green"):
        environment = services[color]["environment"]
        assert "@db:5432/" in environment["DATABASE_URL"]  # the one database of the project
        assert environment["CSRF_SECRET"].startswith("${CSRF_SECRET:?")  # required and shared
        assert "/health" in " ".join(services[color]["healthcheck"]["test"])
    assert services["blue"]["ports"] == ["8111:8000"]
    assert services["green"]["ports"] == ["8112:8000"]


def test_users_reach_the_environments_only_through_the_router(bluegreen):
    router = bluegreen["services"]["router"]

    assert router["ports"] == ["8110:80"]
    assert router["volumes"] == ["./router:/etc/nginx/conf.d:ro"]
    assert bluegreen["services"]["migrate"]["profiles"] == ["migrate"]  # run by the script only


def test_the_switch_reloads_nginx_gracefully_and_records_the_live_environment():
    script = (DEPLOY / "switch.sh").read_text(encoding="utf-8")

    assert "server ${TARGET}:8000;" in script
    assert "nginx -t -q" in script and "nginx -s reload" in script
    assert 'echo "$TARGET" > .live' in script


def test_the_blue_green_deployment_switches_only_after_the_idle_environment_passed():
    script = (DEPLOY / "deploy-bluegreen.sh").read_text(encoding="utf-8")
    order = [
        'migrate "$new"',
        'compose up --detach --no-deps --quiet-pull "$idle"',
        "wait_healthy",
        'smoke "http://localhost:$(port_of_color "$idle")" 10',
        './switch.sh "$idle"',
    ]

    positions = [script.index(step) for step in order]
    assert positions == sorted(positions)
    assert script.count("Nothing was switched") == 2  # both failures leave the live one untouched


def test_the_blue_green_pair_is_removed_even_without_its_records(bluegreen):
    # #350: a clean checkout on a self-hosted runner removes .bluegreen.env; the pair must still
    # be removed, so every variable that Compose requires to read the file is given.
    script = (DEPLOY / "deploy-bluegreen.sh").read_text(encoding="utf-8")
    down = script[script.index("  down)") : script.index(";;", script.index("  down)"))]
    text = (DEPLOY / "bluegreen.yml").read_text(encoding="utf-8")
    required = set(re.findall(r"\$\{([A-Z_]+):\?", text))

    assert 'if [ -f "$VERSIONS" ]' not in down
    assert "down --volumes --remove-orphans" in down
    assert required
    for name in required:
        assert f"{name}=" in down, name
