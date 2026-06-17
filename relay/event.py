"""Relay-specific event logic: validation and filter matching."""

from nostr.event import compute_event_id, verify_signature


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


def validate_event(event: dict) -> str | None:
    """Validate an event's id and signature per NIP-01.

    Returns None if valid, or an "invalid: ..." reason string if not.
    """
    expected_id = compute_event_id(event)
    if event["id"] != expected_id:
        return "invalid: event id does not match"

    if not verify_signature(event["pubkey"], event["sig"], event["id"]):
        return "invalid: signature verification failed"

    return None
