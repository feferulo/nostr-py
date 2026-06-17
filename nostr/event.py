"""NIP-01 event primitives shared by relay and client."""

import hashlib
import json
import time

from coincurve import PrivateKey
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


def make_event(private_key: PrivateKey, content: str = "hello", kind: int = 1,
               created_at: int | None = None, tags: list | None = None) -> dict:
    """Build a valid NIP-01 event signed with the given key."""
    pubkey = private_key.public_key.format(compressed=True)[1:].hex()
    if created_at is None:
        created_at = int(time.time())
    if tags is None:
        tags = []

    event = {
        "pubkey": pubkey,
        "created_at": created_at,
        "kind": kind,
        "tags": tags,
        "content": content,
    }
    event["id"] = compute_event_id(event)
    event["sig"] = private_key.sign_schnorr(bytes.fromhex(event["id"])).hex()

    return event
