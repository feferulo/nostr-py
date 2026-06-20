"""Prometheus metrics for the relay."""

from prometheus_client import Counter

EVENTS_WRITTEN = Counter(
    "relay_events_written_total",
    "Total event write operations committed to storage",
)
