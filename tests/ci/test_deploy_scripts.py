"""Contract tests of the deployment environment and scripts of Lab 9, Task 7 (#289).

They do not deploy anything: the deployments themselves are recorded in docs/lab9-evidence/.
"""

import os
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
