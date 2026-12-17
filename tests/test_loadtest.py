"""The arithmetic and the parsing of the load-test runner (US-25, T-25.1)."""

import asyncio
import random

import pytest

from app.models import Role
from scripts import loadtest
from scripts.loadtest import Sample


def test_percentile_is_the_nearest_rank():
    values = [float(n) for n in range(1, 21)]  # 1..20

    assert loadtest.percentile(values, 0.95) == 19.0
    assert loadtest.percentile(values, 0.50) == 10.0
    assert loadtest.percentile([3.0], 0.95) == 3.0
    assert loadtest.percentile([], 0.95) == 0.0


def test_a_failed_request_is_never_within_the_limit():
    samples = [
        Sample("u", "/", 200, 0.1),
        Sample("u", "/", 200, 2.0),  # exactly the limit counts as within
        Sample("u", "/", 200, 2.01),
        Sample("u", "/appointments", 500, 0.05),
    ]

    summary = loadtest.summarise(samples)

    assert summary.requests == 4 and summary.failed == 1
    assert summary.within_limit == 2
    assert summary.share_within_limit == 0.5
    assert summary.pages["/appointments"]["failed"] == 1


def test_no_requests_give_an_empty_summary():
    summary = loadtest.summarise([])

    assert summary.requests == 0 and summary.share_within_limit == 0.0


def test_ids_are_read_from_the_links_of_a_page():
    html = (
        '<a href="/patients/new">Register</a>'
        '<a href="/patients/12">A</a><a href="/patients/7">B</a>'
    )

    found = loadtest.first_id(html, r'href="/patients/(\d+)"', random.Random(1))

    assert found in {7, 12}
    assert loadtest.first_id("<p>none</p>", r'href="/patients/(\d+)"', random.Random(1)) is None


class FakeResponse:
    def __init__(self, text: str, status_code: int = 200):
        self.text, self.status_code = text, status_code


class FakeClient:
    """Answers every page with links to patient 42, doctor 7 and the record of patient 42."""

    def __init__(self):
        self.urls: list[str] = []

    async def get(self, url, headers=None):
        self.urls.append(url)
        return FakeResponse(
            '<a href="/patients/42">P</a><a href="/doctors/7">D</a>'
            '<a href="/records/patients/42">R</a>'
        )


@pytest.mark.parametrize(
    ("role", "expected"),
    [
        (Role.RECEPTIONIST, ["/", "/patients?q=", "/patients/{patient_id}", "/appointments",
                             "/appointments/new"]),
        (Role.DOCTOR, ["/", "/appointments", "/records/patients/{patient_id}",
                       "/records/patients/{patient_id}/history"]),
        (Role.ADMINISTRATOR, ["/", "/doctors", "/doctors/{doctor_id}", "/staff"]),
    ],
)  # fmt: skip
def test_each_role_opens_its_pages_reported_by_template(role, expected):
    client = FakeClient()
    user = loadtest.VirtualUser(client, "demo.x", role, random.Random(1), think=0)

    asyncio.run(user.scenario()())

    assert [sample.page for sample in user.samples] == expected  # never an id in a page name
    assert any("42" in url or "7" in url for url in client.urls)  # ids taken from the links
    assert all(sample.status == 200 for sample in user.samples)


def test_more_users_than_demo_accounts_are_refused():
    with pytest.raises(ValueError, match="one demo account each"):
        asyncio.run(loadtest.run("http://localhost:1", "x", users=21, duration=1, think=0))
