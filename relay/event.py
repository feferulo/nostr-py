"""Relay-specific event logic: validation and filter matching."""

import re
from enum import Enum, auto

from nostr.event import compute_event_id, verify_signature

_HEX64_RE = re.compile(r"^[0-9a-f]{64}$")

_HEX_VALIDATED_KEYS = frozenset({"ids", "authors", "#e", "#p"})


class KindType(Enum):
    REGULAR = auto()
    REPLACEABLE = auto()
    EPHEMERAL = auto()
    ADDRESSABLE = auto()
    UNDEFINED = auto()


def kind_type(kind: int) -> KindType:
    if 1000 <= kind < 10000 or 4 <= kind < 45 or kind == 1 or kind == 2:
        return KindType.REGULAR
    if 10000 <= kind < 20000 or kind == 0 or kind == 3:
        return KindType.REPLACEABLE
    if 20000 <= kind < 30000:
        return KindType.EPHEMERAL
    if 30000 <= kind < 40000:
        return KindType.ADDRESSABLE
    return KindType.UNDEFINED


class ValidationError(Exception):
    """Raised when an event or filter fails NIP-01 validation."""


def validate_filter(f: dict) -> None:
    """Validate a NIP-01 filter's hex-valued fields.

    Raises ValidationError if any field is invalid.
    """
    for key in _HEX_VALIDATED_KEYS:
        if key in f:
            for value in f[key]:
                if not _HEX64_RE.match(value):
                    raise ValidationError(
                        f"invalid: '{key}' values must be 64-char lowercase hex")


def matches_filter(event: dict, f: dict) -> bool:
    """Check if an event matches a single NIP-01 filter.

    All specified conditions must match (AND logic). An empty filter
    matches everything.
    """
    if "ids" in f and event["id"] not in f["ids"]:
        return False
    if "authors" in f and event["pubkey"] not in f["authors"]:
        return False
    if "kinds" in f and event["kind"] not in f["kinds"]:
        return False
    if "since" in f and event["created_at"] < f["since"]:
        return False
    if "until" in f and event["created_at"] > f["until"]:
        return False
    for key, values in f.items():
        if key.startswith("#") and len(key) == 2 and key[1].isalpha():
            tag_letter = key[1]
            event_tag_values = {
                tag[1] for tag in event["tags"]
                if len(tag) >= 2 and tag[0] == tag_letter
            }
            if not event_tag_values.intersection(values):
                return False
    return True


_REQUIRED_FIELDS = {"id", "pubkey", "created_at", "kind", "tags", "content", "sig"}


def validate_event(event: dict) -> None:
    """Validate an event's structure, id, and signature per NIP-01.

    Raises ValidationError if any required field is missing or if the
    id or signature is invalid.
    """
    missing = _REQUIRED_FIELDS - event.keys()
    if missing:
        raise ValidationError(
            f"invalid: missing fields: {', '.join(sorted(missing))}")

    expected_id = compute_event_id(event)
    if event["id"] != expected_id:
        raise ValidationError("invalid: event id does not match")

    if not verify_signature(event["pubkey"], event["sig"], event["id"]):
        raise ValidationError("invalid: signature verification failed")
