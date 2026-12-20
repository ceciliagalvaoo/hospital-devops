"""CI smoke tests: check the workflow contract that pull-request checks rely on."""

import configparser
import os
import re
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW_FILE = ROOT / ".github" / "workflows" / "ci.yml"
RELEASE_FILE = ROOT / ".github" / "workflows" / "release.yml"
DOCKERFILE = ROOT / "Dockerfile"
COVERAGE_CONFIG = ROOT / ".coveragerc"
CI_SCRIPTS = ROOT / "ci"
# Every job of the pull-request checks is required, so that a job skipped because an earlier
# one failed (a skipped check counts as passed) never lets a pull request through.
REQUIRED_CHECKS = {
    "Lint",
    "Version",
    "Build",
    "Unit tests",
    "Integration tests",
    "Coverage",
    "E2E",
    "Container",
}
DOCKER_BUILD = re.compile(r"docker build(?!x)")  # an image build, not "docker buildx imagetools"


@pytest.fixture(scope="module")
def workflow() -> dict:
    return yaml.safe_load(WORKFLOW_FILE.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def release() -> dict:
    return yaml.safe_load(RELEASE_FILE.read_text(encoding="utf-8"))


def _commands(job: dict) -> str:
    # A job that calls a reusable workflow (uses:) has no steps of its own.
    return " ".join(step.get("run", "") for step in job.get("steps", []))


def _script(name: str) -> str:
    return (CI_SCRIPTS / name).read_text(encoding="utf-8")


def _step(job: dict, command: str) -> dict:
    return next(step for step in job["steps"] if command in step.get("run", ""))


def _triggers(workflow: dict) -> dict:
    # YAML 1.1 reads the bare key "on" as the boolean True.
    return workflow.get("on", workflow.get(True)) or {}


def test_workflow_runs_on_pull_requests_and_pushes_to_main_but_not_on_tags(workflow):
    # Tags are handled by release.yml; building on a tag would publish an untested rebuild.
    triggers = _triggers(workflow)

    assert "main" in triggers["pull_request"]["branches"]
    assert "main" in triggers["push"]["branches"]
    assert "tags" not in triggers["push"]


def test_workflow_defines_required_check_jobs(workflow):
    job_names = {job.get("name") for job in workflow["jobs"].values()}

    assert REQUIRED_CHECKS <= job_names


def test_integration_job_fails_instead_of_skipping_without_database(workflow):
    integration = workflow["jobs"]["integration"]

    assert integration["env"]["CI"] == "true"
    assert "TEST_DATABASE_URL" in integration["env"]
    assert "postgres" in integration["services"]


def test_unit_tests_need_no_database(workflow):
    unit = workflow["jobs"]["unit"]

    assert unit["env"]["CI"] == "true"
    assert "services" not in unit
    assert "TEST_DATABASE_URL" not in unit["env"]


# ---------------------------------------------------------------- stages and scripts (#309)


def test_stages_run_version_then_build_then_unit_and_integration_in_parallel(workflow):
    jobs = workflow["jobs"]

    assert "needs" not in jobs["version"]
    assert jobs["build"]["needs"] == "version"
    assert jobs["unit"]["needs"] == "build"
    assert jobs["integration"]["needs"] == "build"  # not unit: the two run in parallel
    assert set(jobs["coverage"]["needs"]) == {"unit", "integration"}


def test_version_is_computed_once_for_every_event_and_handed_over_as_outputs(workflow):
    version = workflow["jobs"]["version"]
    compute = _step(version, "scripts/image_metadata.py")

    assert version["steps"][0]["with"]["fetch-depth"] == 0  # the version follows the git tags
    assert "if" not in version and "if" not in compute
    assert set(version["outputs"]) == {"version", "channel", "tags", "commit_tag", "image"}
    assert workflow["jobs"]["build"]["steps"][-1]["env"]["VERSION"] == (
        "${{ needs.version.outputs.version }}"
    )


def test_the_workflow_only_orchestrates_the_scripts_of_ci(workflow):
    # The same commands run on a computer: no job builds or tests except through ci/.
    commands = " ".join(_commands(job) for job in workflow["jobs"].values())

    assert "pytest" not in commands
    assert not DOCKER_BUILD.search(commands)
    for job_id in ("build", "unit", "integration", "coverage", "e2e", "container", "verify-image"):
        assert "ci/build.sh" in _commands(workflow["jobs"][job_id]), job_id


def test_the_ci_scripts_are_executable_in_the_repository():
    stage = subprocess.run(
        ["git", "ls-files", "--stage", "ci"], cwd=ROOT, capture_output=True, text=True, check=True
    ).stdout.splitlines()
    modes = {line.split()[-1]: line.split()[0] for line in stage}

    assert modes == {
        "ci/build.sh": "100755",
        "ci/container.sh": "100755",
        "ci/coverage.sh": "100755",
        "ci/test.sh": "100755",
    }


@pytest.mark.parametrize(
    ("args", "env", "message"),
    [
        ([], {}, "usage: ci/test.sh"),
        (["everything"], {}, "unknown test level: everything"),
        (["smoke"], {"SMOKE_IMAGE": ""}, "set SMOKE_IMAGE"),
        (["published"], {"PUBLISHED_IMAGE": ""}, "set PUBLISHED_IMAGE"),
    ],
)
def test_the_test_script_refuses_an_unknown_level_or_a_missing_image(args, env, message):
    result = subprocess.run(
        ["bash", str(CI_SCRIPTS / "test.sh"), *args],
        capture_output=True,
        text=True,
        env={**os.environ, **env},
        check=False,
    )

    assert result.returncode != 0
    assert message in result.stderr


def test_the_test_script_splits_unit_and_integration_by_the_database_marker():
    script = _script("test.sh")

    assert 'marker="not integration"' in script and 'marker="integration"' in script
    assert '"$marker and not smoke and not e2e and not published"' in script


def test_coverage_gate_requires_every_line_and_branch_of_the_application():
    config = configparser.ConfigParser()
    config.read(COVERAGE_CONFIG, encoding="utf-8")

    assert config["run"]["source"] == "app"
    assert config["run"].getboolean("branch") is True
    assert float(config["report"]["fail_under"]) == 100


def test_the_coverage_gate_applies_to_unit_and_integration_tests_together(workflow):
    test_script, coverage_script = _script("test.sh"), _script("coverage.sh")
    coverage = workflow["jobs"]["coverage"]
    downloads = {
        step["with"]["name"]
        for step in coverage["steps"]
        if "download-artifact" in step.get("uses", "")
    }

    # Each test job records its coverage data; the Coverage job combines and gates it.
    assert 'COVERAGE_FILE="test-reports/$level.coverage" python -m coverage run' in test_script
    assert downloads == {"test-results-unit", "test-results-integration"}
    assert "ci/coverage.sh" in _commands(coverage)
    assert "coverage combine" in coverage_script
    # One threshold, in .coveragerc: the last report applies it, nothing lowers it.
    assert coverage_script.rstrip().splitlines()[-1].startswith("python -m coverage report  #")
    assert "--cov-fail-under" not in test_script + coverage_script
    assert "--fail-under=0" not in coverage_script.rstrip().splitlines()[-1]


def test_e2e_job_runs_browser_tests_and_keeps_artifacts_of_failures(workflow):
    e2e_job = workflow["jobs"]["e2e"]
    steps = e2e_job["steps"]
    commands = " ".join(step.get("run", "") for step in steps)
    script = _script("test.sh")
    upload = next(
        step
        for step in steps
        if "upload-artifact" in step.get("uses", "")
        and step["with"]["name"] == "playwright-results"
    )

    assert e2e_job["env"]["CI"] == "true"
    assert "TEST_DATABASE_URL" in e2e_job["env"]
    assert "playwright install" in commands and "chromium firefox" in commands
    assert "ci/test.sh e2e" in commands
    assert 'python -m pytest -v -m "${E2E_MARKER:-e2e}" --browser "$browser"' in script
    assert 'browser="${E2E_BROWSER:-chromium}"' in script
    # An HTML report of every run, per browser, kept with the JUnit reports (Lab 12).
    assert '--html="test-reports/e2e-$browser.html" --self-contained-html' in script
    assert "--tracing retain-on-failure" in script
    assert upload["if"] == "failure()"
    assert upload["with"]["name"] == "playwright-results"


def test_e2e_job_runs_the_ui_smoke_tests_in_firefox_and_keeps_the_reports(workflow):
    e2e = workflow["jobs"]["e2e"]
    steps = e2e["steps"]
    firefox = next(step for step in steps if step.get("env", {}).get("E2E_BROWSER") == "firefox")
    chromium = next(
        step for step in steps if step.get("run") == "ci/test.sh e2e" and not step.get("env")
    )
    stop = _step(e2e, "ci/container.sh stop")
    reports = next(
        step
        for step in steps
        if "upload-artifact" in step.get("uses", "") and step["with"]["name"] == "test-results-e2e"
    )

    assert firefox["run"] == "ci/test.sh e2e"
    assert firefox["env"]["E2E_MARKER"] == "e2e and ui_smoke"
    assert steps.index(chromium) < steps.index(firefox) < steps.index(stop)
    assert reports["if"] == "always()"
    assert reports["with"]["path"] == "test-reports/"


def test_e2e_job_tests_the_container_of_the_image_that_container_built(workflow):
    # Lab 10, #310: the browser tests run against the tested image, not an in-process server.
    e2e = workflow["jobs"]["e2e"]
    steps = e2e["steps"]
    download = next(s for s in steps if "download-artifact" in s.get("uses", ""))
    start = _step(e2e, "ci/container.sh start")
    tests = _step(e2e, "ci/test.sh e2e")
    order = [step.get("run", "") for step in steps]
    fixtures = (ROOT / "tests" / "e2e" / "conftest.py").read_text(encoding="utf-8")

    assert e2e["needs"] == "container"
    assert download["with"]["name"] == "tested-image"
    assert "docker load" in _commands(e2e)
    assert start["env"]["IMAGE"] == "hospital-devops:ci"
    assert '| tee -a "$GITHUB_ENV"' in start["run"]  # the printed BASE_URL reaches the tests
    assert order.index(start["run"]) < order.index(tests["run"])
    assert 'echo "BASE_URL=$base_url"' in _script("container.sh")
    assert 'os.environ.get("BASE_URL"' in fixtures
    assert _step(e2e, "ci/container.sh logs")["if"] == "failure()"
    assert _step(e2e, "ci/container.sh stop")["if"] == "always()"


def test_the_container_script_waits_for_health_and_shows_the_log_when_it_fails():
    script = _script("container.sh")

    assert '"$base_url/health"' in script and '"$(status)" = 200' in script
    assert '"$(status)" != 000' in script  # a port already in use is refused
    assert "{{.State.Running}}" in script  # a container that stopped is not waited for
    assert 'docker logs "$name" >&2\n    exit 1' in script


def test_the_container_script_refuses_an_unknown_command():
    result = subprocess.run(
        ["bash", str(CI_SCRIPTS / "container.sh"), "restart"],
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 2
    assert "usage: ci/container.sh" in result.stderr


def test_no_check_depends_on_a_secret_or_an_environment(workflow):
    # Lab 10, #311: secrets are not passed to workflows of pull requests from forks, and an
    # environment can wait for an approval, so the checks of a pull request use neither.
    for job_id, job in workflow["jobs"].items():
        text = yaml.safe_dump(job)
        if job_id != "publish":  # the only secret is GITHUB_TOKEN, to push the tested image
            assert "secrets." not in text, job_id
        if job.get("name") in REQUIRED_CHECKS:
            assert "environment" not in job, job_id


def test_publish_job_runs_only_on_main_after_all_required_checks(workflow):
    publish = workflow["jobs"]["publish"]
    check_jobs = {
        job_id for job_id, job in workflow["jobs"].items() if job.get("name") in REQUIRED_CHECKS
    }

    assert set(publish["needs"]) == check_jobs
    assert publish["if"] == "github.event_name == 'push' && github.ref == 'refs/heads/main'"
    assert publish["environment"] == "test"


def test_container_job_builds_the_image_once_and_smoke_tests_that_image(workflow):
    container = workflow["jobs"]["container"]
    build = _step(container, "ci/build.sh image")
    smoke = _step(container, "ci/test.sh smoke")
    build_script = _script("build.sh")
    upload = next(
        s
        for s in container["steps"]
        if "upload-artifact" in s.get("uses", "") and s["with"]["name"] == "tested-image"
    )

    assert container["needs"] == "version"
    assert _commands(container).count("ci/build.sh image") == 1
    assert len(DOCKER_BUILD.findall(build_script)) == 1
    assert build["env"] == {
        "VERSION": "${{ needs.version.outputs.version }}",
        "VCS_REF": "${{ github.sha }}",
        "IMAGE_TAG": "hospital-devops:ci",
    }
    assert '--build-arg VCS_REF="${VCS_REF:-$(git rev-parse HEAD)}"' in build_script
    assert smoke["env"]["SMOKE_IMAGE"] == "hospital-devops:ci"
    assert upload["with"]["name"] == "tested-image"
    assert "if" not in upload  # every run hands the image to E2E; only Publish pushes it


def test_publish_job_pushes_the_tested_image_without_building(workflow):
    publish = workflow["jobs"]["publish"]
    commands = _commands(publish)

    assert publish["env"]["TAGS"] == "${{ needs.version.outputs.tags }}"
    assert publish["env"]["COMMIT_TAG"] == "${{ needs.version.outputs.commit_tag }}"

    assert not DOCKER_BUILD.search(commands)
    assert "docker load" in commands
    assert 'docker push "$IMAGE_NAME:build-$COMMIT_TAG"' in commands
    assert "docker buildx imagetools create" in commands
    assert "does not match" in commands  # every name is checked against the tested digest


def test_only_the_publishing_jobs_can_write_packages(workflow, release):
    assert workflow["permissions"] == {"contents": "read"}
    assert release["permissions"] == {"contents": "read"}
    writers = {
        f"{name}:{job_id}"
        for name, flow in (("ci", workflow), ("release", release))
        for job_id, job in flow["jobs"].items()
        if job.get("permissions", {}).get("packages") == "write"
    }

    assert writers == {"ci:publish", "release:promote"}


def test_verify_image_job_checks_the_published_commit_without_credentials(workflow):
    verify = workflow["jobs"]["verify-image"]
    commands = " ".join(step.get("run", "") for step in verify["steps"])

    assert verify["needs"] == ["publish"]
    assert verify["if"] == workflow["jobs"]["publish"]["if"]
    assert "permissions" not in verify
    assert "docker login" not in commands
    assert 'PUBLISHED_IMAGE="$IMAGE_NAME:sha-${GITHUB_SHA::7}"' in commands
    assert "ci/test.sh published" in commands
    assert verify["env"]["EXPECTED_REVISION"] == "${{ github.sha }}"
    assert verify["env"]["EXPECTED_VERSION"] == "${{ needs.publish.outputs.version }}"


def test_release_workflow_runs_only_on_version_tags(release):
    triggers = _triggers(release)

    assert triggers == {"push": {"tags": ["v*"]}}
    assert release["concurrency"]["cancel-in-progress"] is False


def test_release_workflow_promotes_without_building(release):
    commands = " ".join(_commands(job) for job in release["jobs"].values())

    assert not DOCKER_BUILD.search(commands)
    assert "docker push" not in commands
    assert "docker buildx imagetools create" in commands


def test_release_fails_for_a_commit_without_a_tested_image(release):
    promote = release["jobs"]["promote"]
    check = next(s for s in promote["steps"] if "tested image" in s.get("name", ""))

    assert promote["needs"] == "version"
    assert 'imagetools inspect "$IMAGE_NAME:$COMMIT_TAG"' in check["run"]
    assert "exit 1" in check["run"]


def test_releases_need_the_approval_of_the_production_environment(release):
    environment = release["jobs"]["promote"]["environment"]

    assert environment == (
        "${{ needs.version.outputs.channel == 'release' && 'production' || 'test' }}"
    )


def test_only_the_github_release_job_can_write_to_the_repository(release):
    writers = {
        job_id
        for job_id, job in release["jobs"].items()
        if job.get("permissions", {}).get("contents") == "write"
    }
    github_release = release["jobs"]["github-release"]

    assert writers == {"github-release"}
    assert set(github_release["needs"]) == {"version", "promote"}
    assert "--generate-notes" in _commands(github_release)
    assert "--prerelease" in _commands(github_release)


@pytest.mark.parametrize(
    ("job_id", "level", "artifact"),
    [
        ("unit", "unit", "unit"),
        ("integration", "integration", "integration"),
        ("e2e", "e2e", "e2e"),
        ("container", "smoke", "container"),
    ],
)
def test_test_results_are_uploaded_also_when_a_job_fails(workflow, job_id, level, artifact):
    steps = workflow["jobs"][job_id]["steps"]
    upload = next(
        step
        for step in steps
        if "upload-artifact" in step.get("uses", "")
        and step["with"]["name"] == f"test-results-{artifact}"
    )

    assert f"ci/test.sh {level}" in _commands(workflow["jobs"][job_id])
    assert 'report="--junitxml=test-reports/$level.xml"' in _script("test.sh")
    assert upload["if"] == "always()"
    assert upload["with"]["path"] == "test-reports/"


def test_black_box_journeys_run_against_the_image_that_is_published(workflow):
    container = workflow["jobs"]["container"]
    smoke = _step(container, "ci/test.sh smoke")
    journeys = (ROOT / "tests" / "smoke" / "test_black_box_journey.py").read_text(encoding="utf-8")

    assert smoke["env"]["SMOKE_IMAGE"] == "hospital-devops:ci"  # the image Publish pushes
    assert "pytestmark = pytest.mark.smoke" in journeys
    assert "from app" not in journeys  # black box: no application code


def test_runs_on_main_are_not_cancelled_by_newer_runs(workflow):
    assert (
        workflow["concurrency"]["cancel-in-progress"]
        == "${{ github.event_name == 'pull_request' }}"
    )


def test_workflow_uses_application_image_python_version(workflow):
    image = re.search(
        r"^ARG PYTHON_IMAGE=python:(\d+\.\d+)\.\d+", DOCKERFILE.read_text(encoding="utf-8"), re.M
    )

    assert image is not None
    assert workflow["env"]["PYTHON_VERSION"] == image.group(1)


@pytest.mark.skipif(
    os.environ.get("CI_FORCE_FAILURE") != "true",
    reason="Deliberate failure runs only when CI_FORCE_FAILURE=true (manual CI run).",
)
def test_deliberate_failure_marks_check_as_failed():
    pytest.fail("Deliberate failure requested with CI_FORCE_FAILURE=true.")


DEPLOY_FILE = ROOT / ".github" / "workflows" / "deploy.yml"


@pytest.fixture(scope="module")
def deploy() -> dict:
    return yaml.safe_load(DEPLOY_FILE.read_text(encoding="utf-8"))


def test_main_deploys_the_verified_image_to_test_through_the_reusable_workflow(workflow):
    # Lab 10, #312: continuous delivery to test, after Publish and Verify image.
    job = workflow["jobs"]["deploy-test"]

    assert job["uses"] == "./.github/workflows/deploy.yml"
    assert set(job["needs"]) == {"version", "verify-image"}
    assert job["if"] == workflow["jobs"]["publish"]["if"]  # pull requests never deploy
    assert job["with"]["environment"] == "test"
    assert job["with"]["version"] == "${{ needs.version.outputs.commit_tag }}"  # the tested image
    assert job["with"]["bluegreen_from"] == "latest"
    assert job["permissions"] == {"contents": "read"}  # it deploys, it never publishes


def test_releases_deploy_through_the_reusable_workflow_after_promoting(release):
    job = release["jobs"]["deploy"]

    assert job["uses"] == "./.github/workflows/deploy.yml"
    assert set(job["needs"]) == {"version", "promote"}
    assert job["with"]["environment"] == (
        "${{ needs.version.outputs.channel == 'release' && 'production' || 'test' }}"
    )
    assert job["with"]["version"] == "${{ needs.version.outputs.version }}"
    assert job["permissions"] == {"contents": "read"}


def test_a_release_carries_the_deployment_bundle(release):
    commands = _commands(release["jobs"]["github-release"])

    for asset in ("deploy/compose.yml", "deploy/deploy-regular.sh", "deploy/lib.sh"):
        assert asset in commands
    assert "deploy/env.example" in commands
    assert "CSRF_SECRET=\n" in (ROOT / "deploy" / "env.example").read_text(encoding="utf-8")


def test_the_reusable_deployment_takes_one_environment_and_one_version(deploy):
    triggers = _triggers(deploy)
    call = triggers["workflow_call"]["inputs"]

    assert set(call) == {"environment", "version", "image", "bluegreen_from", "drill"}
    assert call["environment"]["required"] and call["version"]["required"]
    assert "workflow_dispatch" in triggers  # the drills are run by hand
    assert deploy["permissions"] == {"contents": "read"}


def test_the_deployment_job_uses_the_environment_its_secret_and_the_chosen_runner(deploy):
    job = deploy["jobs"]["deploy"]
    check = next(s for s in job["steps"] if s.get("name") == "Check the secret of the environment")

    assert job["environment"] == "${{ inputs.environment }}"  # its secrets and protection rules
    assert job["runs-on"] == "${{ vars.DEPLOY_RUNNER || 'ubuntu-latest' }}"
    assert job["concurrency"]["cancel-in-progress"] is False  # a deployment is never cut off
    assert check["env"]["CSRF_SECRET"] == "${{ secrets.CSRF_SECRET }}"
    assert "exit 1" in check["run"]  # a missing secret fails before anything is deployed
    assert job["steps"].index(check) == 1  # right after the checkout


def test_the_deployment_is_verified_rolled_back_and_removed(deploy):
    steps = {step.get("name"): step for step in deploy["jobs"]["deploy"]["steps"]}
    regular = (ROOT / "deploy" / "deploy-regular.sh").read_text(encoding="utf-8")

    deploy_step = steps["Deploy the version, verified by its health check and a smoke test"]
    assert 'deploy/deploy-regular.sh "$VERSION" "$DEPLOY_ENV"' in deploy_step["run"]
    assert "wait_healthy" in regular and "smoke" in regular and "rolling back" in regular
    removal = steps["Remove the ephemeral environment"]
    assert removal["if"] == "always() && env.EPHEMERAL == 'true'"
    assert "down --volumes" in removal["run"] and "rm -f .env" in removal["run"]


def test_only_the_unhealthy_drill_builds_and_it_never_pushes(deploy):
    job = deploy["jobs"]["deploy"]
    builds = [s for s in job["steps"] if DOCKER_BUILD.search(s.get("run", ""))]

    assert [s["if"] for s in builds] == ["inputs.drill == 'unhealthy'"]
    assert "broken.Dockerfile" in builds[0]["run"]
    assert "docker push" not in _commands(job) and "docker login" not in _commands(job)


def test_a_self_hosted_runner_keeps_the_state_of_its_environments(deploy):
    # #350: on a self-hosted runner the environments keep running, so their records and the
    # database password must survive from one deployment to the next.
    steps = deploy["jobs"]["deploy"]["steps"]
    settings = next(s for s in steps if s.get("name") == "Write the settings of the environment")

    assert steps[0]["uses"].startswith("actions/checkout@")
    assert steps[0]["with"]["clean"] == "${{ env.EPHEMERAL == 'true' }}"
    assert '[ "$EPHEMERAL" != true ] && [ -f .env ]' in settings["run"]
    assert "s/^POSTGRES_PASSWORD=//p" in settings["run"]
    assert '[ -n "$password" ] || password="$(openssl rand -hex 16)"' in settings["run"]


def test_the_blue_green_rehearsal_starts_from_nothing_every_time(deploy):
    steps = {step.get("name", ""): step for step in deploy["jobs"]["deploy"]["steps"]}
    run = next(step["run"] for name, step in steps.items() if name.startswith("Blue-green"))

    assert run.index("deploy/deploy-bluegreen.sh down") < run.index("deploy-bluegreen.sh init")


MAINTENANCE_FILE = ROOT / ".github" / "workflows" / "runner-maintenance.yml"


@pytest.fixture(scope="module")
def maintenance() -> dict:
    return yaml.safe_load(MAINTENANCE_FILE.read_text(encoding="utf-8"))


def test_the_runner_is_cleaned_weekly_only_while_it_is_self_hosted(maintenance):
    triggers = _triggers(maintenance)
    job = maintenance["jobs"]["cleanup"]

    assert set(triggers) == {"schedule", "workflow_dispatch"}
    assert len(triggers["schedule"]) == 1
    assert job["runs-on"] == "${{ vars.DEPLOY_RUNNER }}"
    # With ubuntu-latest there is nothing to clean, and a job for an offline runner would wait.
    assert job["if"] == "vars.DEPLOY_RUNNER != '' && vars.DEPLOY_RUNNER != 'ubuntu-latest'"
    assert maintenance["permissions"] == {"contents": "read"}


def test_the_maintenance_removes_only_what_this_project_leaves(maintenance):
    job = maintenance["jobs"]["cleanup"]
    commands = _commands(job)
    names = [step["name"] for step in job["steps"]]

    assert names[0] == "Disk before" and names[-1] == "Disk after"
    assert job["steps"][-1]["if"] == "always()"
    assert job["env"]["REPOSITORY"] == "ghcr.io/${{ github.repository }}"
    assert 'docker image ls "$REPOSITORY"' in commands
    assert "docker ps --all" in commands  # images of containers are kept, for the rollback
    # The machine is shared: nothing that removes other projects' images, containers or volumes.
    for broad in ("system prune", "prune -a", "prune --all", "container prune", "volume prune"):
        assert broad not in commands, broad


def _uploads(workflow_file: Path) -> list[dict]:
    workflow = yaml.safe_load(workflow_file.read_text(encoding="utf-8"))
    return [
        step
        for job in workflow["jobs"].values()
        for step in job.get("steps", [])
        if str(step.get("uses", "")).startswith("actions/upload-artifact@")
    ]


@pytest.mark.parametrize("name", ["ci.yml", "deploy.yml"])
def test_every_artifact_has_a_retention(name):
    uploads = _uploads(ROOT / ".github" / "workflows" / name)

    assert uploads
    for step in uploads:
        assert 1 <= int(step["with"]["retention-days"]) <= 14, step["name"]


def test_dependabot_updates_the_actions_every_week():
    config = yaml.safe_load((ROOT / ".github" / "dependabot.yml").read_text(encoding="utf-8"))

    updates = {update["package-ecosystem"]: update for update in config["updates"]}
    assert updates["github-actions"]["directory"] == "/"
    assert updates["github-actions"]["schedule"]["interval"] == "weekly"


def test_readme_shows_the_status_of_the_ci_workflow_on_main():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")

    assert "actions/workflows/ci.yml/badge.svg?branch=main" in readme
