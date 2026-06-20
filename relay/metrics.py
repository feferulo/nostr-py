"""Prometheus metrics for the relay."""

from prometheus_client import Counter

EVENTS_STORED = Counter(
    "relay_events_stored_total",
    "Total events persisted to storage",
)
