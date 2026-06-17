# 016 — README

**Previous commit**: 2c57265

## What changed

Added a `README.md` at the project root covering:

- What the project is and its three packages (nostr, relay, client).
- Setup and running tests.
- How to start the relay and use the client (with code examples).
- Integration testing with nak.
- Summary of relay features.
- Pointer to INSTRUCTIONS.md for development conventions.

## Why

The project now has enough substance (relay + client + shared primitives,
25 tests, NIP-01 compliance verified with nak) to warrant a proper entry
point for newcomers. A README is the standard way to provide that.

## Decisions made

- **Single README at the root, not per-package.** The three packages are
  one project, not independent libraries. A single file gives the full
  picture.
- **Code examples for both relay and client.** Shows the async context
  manager patterns and basic usage without requiring readers to dig into
  tests.

## Next step

End-to-end integration tests, NIP-11 (relay information document), or
exploring additional NIPs.
