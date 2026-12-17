"""The load test of NFR-01 (US-25, T-25.2): with the seeded demo dataset and 20 concurrent
authenticated users, at least 95% of page requests complete within two seconds.

It starts an isolated stack from the image under test (SMOKE_IMAGE in CI), loads the synthetic
demo dataset, and runs the scenarios of scripts/loadtest.py: each of the 20 users signs in with
its own demo account and uses the pages of its role. The summary and every timed request are
written to test-reports/load.json, which CI keeps with the test results.
"""

import asyncio
import json
import os
from dataclasses import asdict
from pathlib import Path

import pytest

from scripts import loadtest
from tests.compose_stack import ComposeStack
from tests.smoke.conftest import image_setup

pytestmark = pytest.mark.smoke

ROOT = Path(__file__).resolve().parents[2]
REPORT = ROOT / "test-reports" / "load.json"
USERS = 20  # NFR-01
SHARE = 0.95  # NFR-01: at least 95% of page requests ...
LIMIT_SECONDS = 2.0  # ... within two seconds
SEED_PASSWORD = "change-me-dev"  # the value of .env.example, which ComposeStack uses
DURATION = float(os.environ.get("LOAD_TEST_SECONDS", "60"))


@pytest.fixture(scope="module")
def loaded_stack(tmp_path_factory):
    extra_files, source = image_setup()
    stack = ComposeStack(tmp_path_factory.mktemp("env"), extra_files, source)
    try:
        result = stack.up(check=False)
        if result.returncode != 0:
            pytest.fail(f"docker compose up failed:\n{result.stderr}\n{stack.logs()}")
        loaded = stack.compose("run", "--rm", "app", "python", "-m", "app.demo_data", check=False)
        assert loaded.returncode == 0, loaded.stderr
        assert "Loaded the demo dataset" in loaded.stdout
        yield stack
    finally:
        stack.down()


@pytest.fixture(scope="module")
def run(loaded_stack):
    samples, sign_ins = asyncio.run(
        loadtest.run(
            f"http://127.0.0.1:{loaded_stack.port}", SEED_PASSWORD, USERS, DURATION, think=1.0
        )
    )
    summary = loadtest.summarise(samples, LIMIT_SECONDS)
    print()
    print(loadtest.report(summary, sign_ins, USERS, DURATION))
    REPORT.parent.mkdir(exist_ok=True)
    REPORT.write_text(
        json.dumps(
            {
                "users": USERS,
                "duration_seconds": DURATION,
                "summary": asdict(summary),
                "samples": [asdict(sample) for sample in samples],
            },
            indent=1,
        ),
        encoding="utf-8",
    )
    return samples, summary


def test_every_role_used_its_pages_under_load(run):
    samples, summary = run

    # 20 different accounts were signed in and each made requests: the load was real.
    assert len({sample.user for sample in samples}) == USERS
    assert summary.requests >= USERS * 10
    for page in ("/appointments/new", "/records/patients/{patient_id}/history", "/staff"):
        assert page in summary.pages, f"the scenario of {page} did not run"


def test_no_page_request_failed_under_load(run):
    _, summary = run

    failing = {page: row["failed"] for page, row in summary.pages.items() if row["failed"]}
    assert summary.failed == 0, f"failed requests by page: {failing}"


def test_at_least_95_percent_of_page_requests_finish_within_two_seconds(run):
    _, summary = run

    slowest = sorted(summary.pages.items(), key=lambda item: -item[1]["p95"])[:3]
    assert summary.share_within_limit >= SHARE, (
        f"{summary.within_limit} of {summary.requests} page requests "
        f"({summary.share_within_limit:.2%}) within {LIMIT_SECONDS} s; slowest pages: {slowest}"
    )
