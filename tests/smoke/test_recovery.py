"""The crash and recovery test of NFR-02 (US-25, T-25.4): when the application process crashes,
the container is restarted (the restart policy of #153) and the application serves requests
again within 30 seconds, with its data and the sessions of signed-in users intact.

The crash is simulated by killing the process itself, as the kernel's out-of-memory killer
would. `docker kill` and `docker stop` would not do: Docker treats them as deliberate stops and
does not restart the container. The recovery times are written to test-reports/recovery.json.
"""

import json
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from tests.smoke.test_black_box_journey import SEED_PASSWORD, Browser

pytestmark = pytest.mark.smoke

ROOT = Path(__file__).resolve().parents[2]
REPORT = ROOT / "test-reports" / "recovery.json"
LIMIT_SECONDS = 30  # NFR-02
# An image that the stack has already pulled, used only to send the signal from outside.
SIGNAL_IMAGE = "postgres:17-alpine"
recoveries: list[dict] = []


def inspect(container: str) -> dict:
    output = subprocess.run(
        ["docker", "inspect", container], capture_output=True, text=True, check=True
    ).stdout
    return json.loads(output)[0]


def health_status(port: int) -> int:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=2) as response:
            return response.status
    except urllib.error.HTTPError as error:
        return error.code
    except (urllib.error.URLError, ConnectionError, TimeoutError):
        return 0  # nothing answers yet


def kill_the_process(stack, container: str) -> None:
    """SIGKILL to the application process from the host's process namespace: a crash."""
    pid = inspect(container)["State"]["Pid"]
    subprocess.run(
        ["docker", "run", "--rm", "--pid=host", "--entrypoint", "kill", SIGNAL_IMAGE,
         "-KILL", str(pid)],
        capture_output=True, text=True, check=True,
    )  # fmt: skip


def let_the_process_exit(stack, container: str) -> None:
    """SIGTERM to the application process from inside: it shuts down and exits with code 0."""
    stack.compose(
        "exec", "-T", "app", "python", "-c", "import os, signal; os.kill(1, signal.SIGTERM)"
    )


@pytest.fixture(scope="module")
def app(stack):
    assert stack.get_health()[0] == 200
    seeded = stack.compose("run", "--rm", "app", "python", "-m", "app.seed")
    assert seeded.returncode == 0, seeded.stderr
    container = stack.compose("ps", "--quiet", "app").stdout.strip()

    receptionist = Browser(f"http://127.0.0.1:{stack.port}")
    assert receptionist.log_in("dev.receptionist", SEED_PASSWORD).status == 200
    created = receptionist.post(
        "/api/patients", {"full_name": "Recovery Synthetic Patient", "date_of_birth": "1985-03-09"}
    )
    assert created.status == 201
    yield stack, container, receptionist, created.json()["record_number"]
    REPORT.parent.mkdir(exist_ok=True)
    REPORT.write_text(json.dumps(recoveries, indent=1), encoding="utf-8")


@pytest.mark.parametrize(
    ("cause", "end_the_process"),
    [
        ("crash 1: SIGKILL", kill_the_process),
        ("crash 2: SIGKILL", kill_the_process),
        ("crash 3: SIGKILL", kill_the_process),
        ("exit with code 0: SIGTERM", let_the_process_exit),
    ],
)
def test_the_application_recovers_within_30_seconds(app, cause, end_the_process):
    stack, container, receptionist, record_number = app
    before = inspect(container)

    end_the_process(stack, container)
    started = time.monotonic()
    # The process is gone: the application stops answering (not a request that was slow).
    while health_status(stack.port) == 200:
        assert time.monotonic() - started < 10, "the process did not stop"
        time.sleep(0.05)

    while True:
        state = inspect(container)["State"]
        healthy = state.get("Health", {}).get("Status") == "healthy"
        if state["Pid"] not in (0, before["State"]["Pid"]) and healthy:
            if health_status(stack.port) == 200:
                break
        elapsed = time.monotonic() - started
        assert elapsed < LIMIT_SECONDS, f"{cause}: not healthy after {elapsed:.1f} s: {state}"
        time.sleep(0.25)
    seconds = round(time.monotonic() - started, 1)
    recoveries.append({"cause": cause, "seconds": seconds, "limit_seconds": LIMIT_SECONDS})
    print(f"\n{cause}: healthy again after {seconds} s")

    # Docker restarted the same container: no new one was created by anything else.
    assert inspect(container)["RestartCount"] == before["RestartCount"] + 1
    # The data and the session survived: the user signed in before the crash finds the patient.
    found = receptionist.request("GET", f"/api/patients?q={record_number}")
    assert found.status == 200
    assert [p["record_number"] for p in found.json()["patients"]] == [record_number]
