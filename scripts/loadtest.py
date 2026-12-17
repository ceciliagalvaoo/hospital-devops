"""Authenticated load-test scenarios against a running application (US-25, T-25.1).

Each virtual user signs in with its own demo account (``python -m app.demo_data``) and then
repeats the pages of its role, as a receptionist, a doctor or an administrator would, until
the duration is over. Every page request is timed from the request to the last byte of the
response. Only pages are measured (GET requests that return HTML); the sign-in is timed
separately, because NFR-01 is about page requests.

The scenarios are black-box: the ids they open (a patient, a doctor, a record) are read from the
links of the pages before, never from the database.

Usage:
    python scripts/loadtest.py --base-url http://localhost:8000 --password <SEED_PASSWORD> \
        [--users 20] [--duration 60] [--think 1.0] [--json results.json]
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import random
import re
import sys
import time
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.demo_data import SURNAMES, demo_logins  # noqa: E402
from app.models import Role  # noqa: E402

LIMIT_SECONDS = 2.0  # NFR-01
CSRF_FIELD = re.compile(r'name="csrf_token" value="([^"]+)"')


@dataclass(frozen=True)
class Sample:
    """One timed page request. ``page`` is the route template, never an id."""

    user: str
    page: str
    status: int
    seconds: float


@dataclass
class Summary:
    requests: int
    failed: int
    within_limit: int
    share_within_limit: float
    p50: float
    p95: float
    max: float
    pages: dict[str, dict[str, float]] = field(default_factory=dict)


def percentile(values: Sequence[float], share: float) -> float:
    """The nearest-rank percentile: the smallest value that ``share`` of the values do not
    exceed. 0.0 for no values."""
    if not values:
        return 0.0
    ordered = sorted(values)
    rank = max(1, math.ceil(share * len(ordered)))
    return ordered[rank - 1]


def summarise(samples: Sequence[Sample], limit: float = LIMIT_SECONDS) -> Summary:
    """The totals of the run. A request that failed (status other than 200) counts as not
    within the limit, whatever its time."""
    ok = [s for s in samples if s.status == 200]
    within = [s for s in ok if s.seconds <= limit]
    seconds = [s.seconds for s in samples]
    pages = {}
    for page in sorted({s.page for s in samples}):
        times = [s.seconds for s in samples if s.page == page]
        pages[page] = {
            "requests": len(times),
            "failed": sum(1 for s in samples if s.page == page and s.status != 200),
            "p95": round(percentile(times, 0.95), 4),
            "max": round(max(times), 4),
        }
    return Summary(
        requests=len(samples),
        failed=len(samples) - len(ok),
        within_limit=len(within),
        share_within_limit=len(within) / len(samples) if samples else 0.0,
        p50=round(percentile(seconds, 0.50), 4),
        p95=round(percentile(seconds, 0.95), 4),
        max=round(max(seconds), 4) if seconds else 0.0,
        pages=pages,
    )


def first_id(html: str, pattern: str, rng: random.Random) -> int | None:
    """A random id among the links of the page that match ``pattern`` (one group)."""
    ids = sorted({int(found) for found in re.findall(pattern, html)})
    return rng.choice(ids) if ids else None


class VirtualUser:
    def __init__(self, client, login: str, role: Role, rng: random.Random, think: float):
        self.client, self.login, self.role, self.rng, self.think = client, login, role, rng, think
        self.samples: list[Sample] = []

    async def page(self, url: str, template: str) -> str:
        started = time.perf_counter()
        response = await self.client.get(url, headers={"Accept": "text/html"})
        body = response.text  # the whole body is read before the clock stops
        self.samples.append(
            Sample(self.login, template, response.status_code, time.perf_counter() - started)
        )
        if self.think:
            await asyncio.sleep(self.rng.uniform(0.5 * self.think, 1.5 * self.think))
        return body

    async def sign_in(self, password: str) -> float:
        started = time.perf_counter()
        form = await self.client.get("/login")
        token = CSRF_FIELD.search(form.text)
        if token is None:
            raise RuntimeError(f"no CSRF token on the login page for {self.login}")
        response = await self.client.post(
            "/login",
            data={"login": self.login, "password": password, "csrf_token": token.group(1)},
            follow_redirects=False,
        )
        if response.status_code != 303:
            raise RuntimeError(f"{self.login} could not sign in: HTTP {response.status_code}")
        return time.perf_counter() - started

    async def receptionist(self) -> None:
        await self.page("/", "/")
        found = await self.page(f"/patients?q={self.rng.choice(SURNAMES)}", "/patients?q=")
        patient = first_id(found, r'href="/patients/(\d+)"', self.rng)
        if patient is not None:
            await self.page(f"/patients/{patient}", "/patients/{patient_id}")
        await self.page("/appointments", "/appointments")
        await self.page("/appointments/new", "/appointments/new")

    async def doctor(self) -> None:
        await self.page("/", "/")
        listing = await self.page("/appointments", "/appointments")
        patient = first_id(listing, r'href="/records/patients/(\d+)"', self.rng)
        if patient is not None:
            await self.page(f"/records/patients/{patient}", "/records/patients/{patient_id}")
            await self.page(
                f"/records/patients/{patient}/history", "/records/patients/{patient_id}/history"
            )

    async def administrator(self) -> None:
        await self.page("/", "/")
        listing = await self.page("/doctors", "/doctors")
        doctor = first_id(listing, r'href="/doctors/(\d+)"', self.rng)
        if doctor is not None:
            await self.page(f"/doctors/{doctor}", "/doctors/{doctor_id}")
        await self.page("/staff", "/staff")

    def scenario(self) -> Callable:
        return {
            Role.RECEPTIONIST: self.receptionist,
            Role.DOCTOR: self.doctor,
            Role.ADMINISTRATOR: self.administrator,
        }[self.role]


async def run(
    base_url: str, password: str, users: int, duration: float, think: float, seed: int = 1
) -> tuple[list[Sample], list[float]]:
    """Run ``users`` virtual users for ``duration`` seconds; returns the page samples and the
    sign-in times."""
    import httpx2

    accounts = demo_logins()
    if users > len(accounts):
        raise ValueError(f"at most {len(accounts)} users: one demo account each")
    limits = httpx2.Limits(max_connections=users, max_keepalive_connections=users)
    clients = [
        httpx2.AsyncClient(base_url=base_url, timeout=30, limits=limits) for _ in range(users)
    ]
    people = [
        VirtualUser(client, login, role, random.Random(seed + n), think)
        for n, (client, (login, role)) in enumerate(zip(clients, accounts, strict=False))
    ]
    try:
        sign_ins = await asyncio.gather(*(person.sign_in(password) for person in people))
        deadline = time.monotonic() + duration

        async def loop(person: VirtualUser) -> None:
            scenario = person.scenario()
            while time.monotonic() < deadline:
                await scenario()

        await asyncio.gather(*(loop(person) for person in people))
    finally:
        await asyncio.gather(*(client.aclose() for client in clients))
    return [sample for person in people for sample in person.samples], list(sign_ins)


def report(summary: Summary, sign_ins: Sequence[float], users: int, duration: float) -> str:
    lines = [
        f"users: {users}   duration: {duration:.0f} s   page requests: {summary.requests}"
        f"   failed: {summary.failed}",
        f"within {LIMIT_SECONDS:.0f} s: {summary.within_limit} of {summary.requests}"
        f" ({summary.share_within_limit:.2%})   p50: {summary.p50 * 1000:.0f} ms"
        f"   p95: {summary.p95 * 1000:.0f} ms   max: {summary.max * 1000:.0f} ms",
        f"sign-in: max {max(sign_ins, default=0) * 1000:.0f} ms (not a page request)",
        "",
        f"{'page':42} {'requests':>8} {'failed':>6} {'p95 ms':>8} {'max ms':>8}",
    ]
    for page, row in summary.pages.items():
        lines.append(
            f"{page:42} {row['requests']:>8.0f} {row['failed']:>6.0f}"
            f" {row['p95'] * 1000:>8.0f} {row['max'] * 1000:>8.0f}"
        )
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--base-url", default="http://localhost:8000")
    parser.add_argument("--password", required=True, help="SEED_PASSWORD of the demo accounts")
    parser.add_argument("--users", type=int, default=20)
    parser.add_argument("--duration", type=float, default=60.0, help="seconds")
    parser.add_argument("--think", type=float, default=1.0, help="mean pause between pages")
    parser.add_argument("--json", type=Path, help="write the summary and samples here")
    args = parser.parse_args(argv)

    samples, sign_ins = asyncio.run(
        run(args.base_url, args.password, args.users, args.duration, args.think)
    )
    summary = summarise(samples)
    print(report(summary, sign_ins, args.users, args.duration))
    if args.json:
        args.json.write_text(
            json.dumps(
                {"summary": asdict(summary), "samples": [asdict(s) for s in samples]}, indent=1
            ),
            encoding="utf-8",
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
