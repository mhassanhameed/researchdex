"""Prometheus metrics shared across the backend.

Metrics live in a dedicated registry (not the global default) so tests can create
many apps without "duplicated timeseries" errors and so `/metrics` exposes only
what we define. Labels use the *route template* (`/papers/{paper_id}`), never the
raw URL, to keep label cardinality bounded.
"""

from __future__ import annotations

from prometheus_client import (
    CONTENT_TYPE_LATEST,
    CollectorRegistry,
    Counter,
    Gauge,
    Histogram,
    generate_latest,
)

REGISTRY = CollectorRegistry(auto_describe=True)

HTTP_REQUESTS_TOTAL = Counter(
    "researchdex_http_requests_total",
    "HTTP requests handled, by method, route template and status code.",
    labelnames=("method", "route", "status"),
    registry=REGISTRY,
)

HTTP_REQUEST_DURATION_SECONDS = Histogram(
    "researchdex_http_request_duration_seconds",
    "HTTP request latency in seconds, by method and route template.",
    labelnames=("method", "route"),
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0),
    registry=REGISTRY,
)

HTTP_REQUESTS_IN_FLIGHT = Gauge(
    "researchdex_http_requests_in_flight",
    "HTTP requests currently being processed.",
    registry=REGISTRY,
)

DEPENDENCY_UP = Gauge(
    "researchdex_dependency_up",
    "1 if the dependency answered the last readiness probe, else 0.",
    labelnames=("dependency",),
    registry=REGISTRY,
)


# ---------------------------------------------------------------- event system
EVENTS_APPENDED_TOTAL = Counter(
    "researchdex_events_appended_total",
    "Events durably stored, by event type.",
    labelnames=("type",),
    registry=REGISTRY,
)

EVENT_PUBLISH_FAILURES_TOTAL = Counter(
    "researchdex_event_publish_failures_total",
    "Stored events that could not be announced on Redis (clients catch up from Postgres).",
    registry=REGISTRY,
)

WEBSOCKET_CONNECTIONS = Gauge(
    "researchdex_websocket_connections",
    "Open run-event WebSocket connections.",
    registry=REGISTRY,
)


def render_latest() -> tuple[bytes, str]:
    """Serialise the registry in Prometheus text format."""
    return generate_latest(REGISTRY), CONTENT_TYPE_LATEST
