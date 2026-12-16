"""Unit tests of the request metrics (US-26, #157): labels, error statuses, durations and the
metrics server. They need no database."""

import socket
import urllib.request

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from prometheus_client import REGISTRY

from app import db, metrics
from app.main import app as hospital_app


def requests_count(method: str, route: str, status: str) -> float:
    labels = {"method": method, "route": route, "status": status}
    return REGISTRY.get_sample_value("http_requests_total", labels) or 0.0


def durations_count(method: str, route: str) -> float:
    labels = {"method": method, "route": route}
    return REGISTRY.get_sample_value("http_request_duration_seconds_count", labels) or 0.0


def slow_requests(method: str, route: str) -> float:
    """Requests that took longer than 2 s: the total minus the 2 s bucket (NFR-01)."""
    labels = {"method": method, "route": route}
    under = REGISTRY.get_sample_value(
        "http_request_duration_seconds_bucket", {**labels, "le": "2.0"}
    )
    return durations_count(method, route) - (under or 0.0)


@pytest.fixture(scope="module")
def client() -> TestClient:
    """A small application with the middleware, so that the tests control each outcome."""
    application = FastAPI()
    application.add_middleware(metrics.RequestMetrics)

    @application.get("/things/{thing_id}")
    def read_thing(thing_id: int) -> dict[str, int]:
        if thing_id == 0:
            raise HTTPException(status_code=404, detail="Not Found")
        return {"thing_id": thing_id}

    @application.post("/crash")
    def crash() -> None:
        raise RuntimeError("unexpected failure")

    return TestClient(application, raise_server_exceptions=False)


def test_a_request_is_counted_and_timed_by_its_route_template(client):
    before = requests_count("GET", "/things/{thing_id}", "200")
    timed = durations_count("GET", "/things/{thing_id}")

    assert client.get("/things/7").status_code == 200

    assert requests_count("GET", "/things/{thing_id}", "200") == before + 1
    assert durations_count("GET", "/things/{thing_id}") == timed + 1
    assert slow_requests("GET", "/things/{thing_id}") == 0


def test_identifiers_in_the_path_never_become_labels(client):
    client.get("/things/123456")
    client.get("/things/654321")

    exposed = REGISTRY.collect()
    values = {
        value
        for metric in exposed
        if metric.name.startswith("http_request")
        for sample in metric.samples
        for value in sample.labels.values()
    }
    assert not any("123456" in value or "654321" in value for value in values)


def test_handled_errors_keep_their_status(client):
    before = requests_count("GET", "/things/{thing_id}", "404")

    assert client.get("/things/0").status_code == 404

    assert requests_count("GET", "/things/{thing_id}", "404") == before + 1


def test_an_unhandled_exception_is_counted_as_500(client):
    before = requests_count("POST", "/crash", "500")

    assert client.post("/crash").status_code == 500

    assert requests_count("POST", "/crash", "500") == before + 1


def test_unknown_paths_and_methods_share_one_label_value(client):
    before = requests_count("GET", metrics.UNMATCHED_ROUTE, "404")
    other = requests_count(metrics.OTHER_METHOD, metrics.UNMATCHED_ROUTE, "404")

    client.get("/patients/Maria-Silva/diagnosis")
    client.request("BREW", "/coffee")

    assert requests_count("GET", metrics.UNMATCHED_ROUTE, "404") == before + 1
    assert requests_count(metrics.OTHER_METHOD, metrics.UNMATCHED_ROUTE, "404") == other + 1


def test_the_hospital_application_records_its_requests():
    hospital_app.dependency_overrides[db.database_is_available] = lambda: True
    try:
        before = requests_count("GET", "/health", "200")
        static = requests_count("GET", metrics.STATIC_ROUTE, "200")

        TestClient(hospital_app).get("/health")
        TestClient(hospital_app).get("/static/styles.css")

        assert requests_count("GET", "/health", "200") == before + 1
        assert requests_count("GET", metrics.STATIC_ROUTE, "200") == static + 1
    finally:
        hospital_app.dependency_overrides.clear()


def test_the_application_port_serves_no_metrics():
    hospital_app.dependency_overrides[db.database_is_available] = lambda: True
    try:
        response = TestClient(hospital_app).get("/metrics", headers={"accept": "text/plain"})
    finally:
        hospital_app.dependency_overrides.clear()

    assert response.status_code == 404
    assert "http_requests_total" not in response.text


def test_no_metrics_server_without_metrics_port(monkeypatch):
    monkeypatch.delenv("METRICS_PORT", raising=False)

    assert metrics.metrics_port() is None


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def test_the_metrics_port_serves_the_metrics_while_the_application_runs(monkeypatch):
    port = free_port()
    monkeypatch.setenv("METRICS_PORT", str(port))
    hospital_app.dependency_overrides[db.database_is_available] = lambda: True
    try:
        with TestClient(hospital_app) as client:
            client.get("/health")
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/metrics", timeout=5) as reply:
                exposed = reply.read().decode()
    finally:
        hospital_app.dependency_overrides.clear()

    assert 'http_requests_total{method="GET",route="/health",status="200"}' in exposed
    assert "http_request_duration_seconds_bucket" in exposed
    with pytest.raises(OSError), socket.create_connection(("127.0.0.1", port), timeout=1):
        pass
