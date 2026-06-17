import hashlib
import json

from coincurve._libsecp256k1 import ffi, lib

_ctx = ffi.gc(
    lib.secp256k1_context_create(769),
    lib.secp256k1_context_destroy,
)


def compute_event_id(event: dict) -> str:
    """NIP-01: id = sha256 of [0, pubkey, created_at, kind, tags, content]"""
    serialized = json.dumps(
        [0, event["pubkey"], event["created_at"], event["kind"],
         event["tags"], event["content"]],
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def verify_signature(pubkey_hex: str, sig_hex: str, id_hex: str) -> bool:
    """Verify a Schnorr signature over the event id using the x-only pubkey."""
    try:
        pubkey_bytes = bytes.fromhex(pubkey_hex)
        sig_bytes = bytes.fromhex(sig_hex)
        id_bytes = bytes.fromhex(id_hex)

        xonly_pubkey = ffi.new("secp256k1_xonly_pubkey *")
        if lib.secp256k1_xonly_pubkey_parse(_ctx, xonly_pubkey, pubkey_bytes) != 1:
            return False

        return lib.secp256k1_schnorrsig_verify(
            _ctx, sig_bytes, id_bytes, 32, xonly_pubkey
        ) == 1
    except Exception:
        return False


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
