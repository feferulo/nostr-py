# 020 — SQLite storage

**Previous commit**: e414d47

## What changed

Replaced in-memory event storage with SQLite via a new `EventStorage`
class (`relay/storage.py`). `RelayServer` now accepts a `db_path`
parameter (defaults to `:memory:` for backward compatibility).

Added a persistence test that verifies events survive a server restart
by creating two separate `RelayServer` instances sharing the same
`db_path`.

Introduced `tests/relay/conftest.py` with pytest fixtures (`db_path`,
`relay_server`, `make_relay_server`) and migrated all relay tests to
use the `relay_server` fixture instead of constructing `RelayServer`
directly.

Updated DECISIONS.md and README to reflect the new storage layer.

## Why

The in-memory store had no persistence — events were lost when the
server stopped. A persistence test (two server instances, same
database) demanded durable storage, and SQLite fits naturally: it's
stdlib, file-based, and matches the `db_path` interface.

## Decisions made

- **SQLite, not Postgres or another external database.** SQLite is
  stdlib, zero-config, and file-based. No deployment dependency for
  a project still exploring performance characteristics.
- **`:memory:` as default `db_path`.** Existing tests don't need
  persistence and run faster without disk I/O. The persistence test
  explicitly passes a file path via the `make_relay_server` fixture.
- **WAL journal mode.** Enables concurrent reads while writing, which
  matters once multiple connections query simultaneously.
- **Query filtering still in Python.** `EventStorage.query()` loads
  all rows and applies `matches_filter` in Python. Keeps filter logic
  in one place. If stress tests reveal this as a bottleneck, filtering
  can move to SQL.
- **`conftest.py` fixtures for relay tests.** Centralizes server
  creation so constructor changes propagate to one place. Idiomatic
  pytest, though less explicit than inline construction — a tradeoff
  in favor of maintainability.

## Next step

Replaceable events (kinds 0, 3, 10000–19999) — the first of the
kind-range storage policies from NIP-01.
