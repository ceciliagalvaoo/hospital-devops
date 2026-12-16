"""Request metrics for the monitoring dashboard (US-26, NFR-07).

Every HTTP request is counted and timed by method, route and status code. The route label is the
template of the matched route, such as /patients/{patient_id}, never the requested path: no
identifier, name or other value sent by a user becomes a label (third criterion of US-26), and
the number of series stays bounded. Error rates are the requests with a 5xx (or 4xx) status.

The metrics are served on their own port, METRICS_PORT, set in the container image. That port is
not published: only containers on the same network, such as Prometheus, reach it, so the
application's public port serves no metrics.
"""

import os
import time
from contextlib import asynccontextmanager

from prometheus_client import Counter, Histogram, start_http_server
from starlette.types import ASGIApp, Message, Receive, Scope, Send

REQUESTS = Counter(
    "http_requests",
    "HTTP requests handled, by method, route template and status code.",
    ["method", "route", "status"],
)
# Bucket bounds in seconds; 2 s is the page-time limit of NFR-01.
DURATION_BUCKETS = (0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.0, 5.0, 10.0)
DURATION = Histogram(
    "http_request_duration_seconds",
    "Time to handle an HTTP request, by method and route template.",
    ["method", "route"],
    buckets=DURATION_BUCKETS,
)

STATIC_ROUTE = "/static"
UNMATCHED_ROUTE = "unmatched"
# Standard methods; anything else a client sends is one label value, not one per word.
KNOWN_METHODS = {"GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"}
OTHER_METHOD = "other"


def route_label(scope: Scope) -> str:
    """The template of the route that handled the request, never the path itself."""
    route = scope.get("route")
    if route is not None and getattr(route, "path", None):
        return route.path
    if scope.get("path", "").startswith(STATIC_ROUTE + "/"):
        return STATIC_ROUTE
    return UNMATCHED_ROUTE


def method_label(scope: Scope) -> str:
    method = scope.get("method", "")
    return method if method in KNOWN_METHODS else OTHER_METHOD


class RequestMetrics:
    """ASGI middleware that records REQUESTS and DURATION for every HTTP request. A request that
    raises an unhandled exception is recorded with status 500, the response the server sends."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        status = 500

        async def send_with_status(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
            await send(message)

        start = time.perf_counter()
        try:
            await self.app(scope, receive, send_with_status)
        finally:
            method, route = method_label(scope), route_label(scope)
            DURATION.labels(method, route).observe(time.perf_counter() - start)
            REQUESTS.labels(method, route, str(status)).inc()


def metrics_port() -> int | None:
    """The port of the metrics server, or None when METRICS_PORT is not set (tests and a local
    uvicorn started by hand serve no metrics)."""
    value = os.environ.get("METRICS_PORT", "").strip()
    return int(value) if value else None


@asynccontextmanager
async def serve_metrics(_application):
    """Lifespan of the application: serve the metrics while it runs."""
    port = metrics_port()
    server = None
    if port is not None:
        server, _thread = start_http_server(port)
    try:
        yield
    finally:
        if server is not None:
            server.shutdown()
            server.server_close()
