# 006 — Tag filter matching

**Previous commit**: 130cd07

## What changed

The relay now supports `#<single-letter>` tag filters in REQ, completing
all NIP-01 filter fields.

A filter key like `"#p": ["<pubkey1>", "<pubkey2>"]` matches events that
have at least one `["p", ...]` tag whose second element is in the filter's
value list. Per NIP-01: "the event and filter condition values must have at
least one item in common."

New test:
- `test_req_filters_by_tag` — three events (one with a matching `p` tag,
  one with a different `p` tag, one with no tags). Filter `#p` returns
  only the matching event.

The `make_event` helper now accepts an optional `tags` parameter.

## Why

NIP-01 specifies tag filters as part of the core filter mechanism. Tags
are how Nostr encodes references between events (`#e`) and mentions of
users (`#p`), so filtering by them is essential for real client use cases.

## Decisions made

- **Tag filter keys identified by pattern `#<single alpha char>`.** The
  check is `key.startswith("#") and len(key) == 2 and key[1].isalpha()`,
  which matches exactly the NIP-01 spec: `#<single-letter (a-zA-Z)>`.
- **Only the second element of a tag is matched.** NIP-01 tags are arrays
  where the first element is the tag name and subsequent elements are
  values. We match against `tag[1]` (the primary value). If a future NIP
  requires matching against additional tag positions, a test will drive it.
- **Set intersection for matching.** Event tag values are collected into a
  set and intersected with filter values — efficient and correct for the
  "at least one in common" requirement.

## Next step

All NIP-01 filter fields are now implemented. Remaining NIP-01 concerns:
duplicate event handling (respond with `["OK", id, true, "duplicate:"]`),
REQ replacing an existing subscription with the same sub_id, or starting
on a basic client.
