"""Prometheus metrics for the relay."""

from prometheus_client import Histogram

EVENT_PROCESSING_TIME = Histogram(
    "relay_event_processing_seconds",
    "Time to process an EVENT message end-to-end",
)

QUERY_TIME = Histogram(
    "relay_query_seconds",
    "Time to execute a REQ query against storage",
)

REQ_TIME = Histogram(
    "relay_req_seconds",
    "Time to process a REQ message end-to-end, from message receipt to EOSE sent",
)
