# 012 — Client package and test restructure

**Previous commit**: 3600e05

## What changed

1. **Created the `client/` package** with a minimal `NostrClient` class
   that connects to a relay as an async context manager.

2. **Restructured tests** into subdirectories mirroring the packages:
   - `tests/relay/` — all relay tests (moved from `tests/`)
   - `tests/client/` — client tests
   - Imports updated from `tests.test_event` to `tests.relay.test_event`.

3. **Updated `pyproject.toml`** to include `client` as an installable
   package alongside `relay`.

4. **Updated INSTRUCTIONS.md** Rule 6 to reflect the new directory layout.

New test:
- `test_client_connects_to_relay` — the client connects to a running relay
  and reports `connected == True`.

## Why

The project is growing beyond a single relay package. Separating tests by
package keeps the test directory navigable and makes it clear which tests
belong to which component. The client package is the next major piece of
NIP-01 — the other half of the protocol.

## Decisions made

- **Tests organized by package, not flat.** `tests/relay/` and
  `tests/client/` mirror the top-level packages. `__init__.py` files added
  to enable cross-package imports (e.g. `make_event` helper).
- **No `src/` layout.** The editable install via `uv` already prevents
  import ambiguity. Adding `src/` would require restructuring with no
  functional benefit.
- **`NostrClient` uses async context manager.** Matches the `RelayServer`
  pattern and ensures clean connection lifecycle.

## Next step

Client publishes an event — this will force `make_event` logic to move
from the test helper into the client package, beginning the code
factoring between relay and client.
