# 038 — Static type checking, read/write protocols, pre-commit hook

**Previous commit**: (037, uncommitted at time of writing)

## What changed

- Added `mypy` as a dev dependency.
- Added `EventReader` (`relay/storage.py`), a `typing.Protocol` exposing
  only `query(filters) -> list[dict]`. `RelayServer._storage` is now
  typed as `EventReader` rather than the full `EventStorage`, since
  `RelayServer` only ever calls `.query()` on it — writes go through
  `write_submitter`. `EventStorage` needed no changes to satisfy the
  protocol (Python protocols are structural).
- Added `WriteSubmitter` (`relay/store_event.py`), a `typing.Protocol`
  declaring `async def submit(self, event: dict) -> dict`. Types the
  `write_submitter` constructor parameter and attribute on
  `RelayServer`, which previously had no annotation at all — `mypy`
  wasn't checking anything about how it was used or what could satisfy
  it. `StoreEvent`, `WriteQueue`, and test fakes all satisfy it
  structurally with no shared base class.
- Fixed one pre-existing type error `mypy` surfaced immediately:
  `WriteQueue.receive()` unpacked `blpop`'s result without accounting
  for its `Optional` return type. Added an `assert result is not None`,
  documenting the actual invariant (`timeout=0` blocks forever, so it
  never returns `None`) in a way both mypy and a future reader can see.
- Added `.githooks/pre-commit`, tracked in git, running `mypy relay/`
  and blocking the commit on failure. Activated locally via
  `git config core.hooksPath .githooks`; documented as a one-time setup
  step in README.md, since git doesn't auto-activate hooks from repo
  content for any clone, including this one.
- Added `storage`/`store_event` fixtures to `tests/relay/conftest.py`,
  removing repeated `EventStorage(":memory:")` / `StoreEvent(storage)`
  construction across `test_store_event.py`'s four tests.

## Why

Came out of a design conversation about whether `RelayServer` holding a
full read-and-write `EventStorage` reference (when it only ever calls
`.query()` itself) was a real gap in the "writes only through
write_submitter" invariant from iteration 037. It is one: nothing
previously stopped a future change from calling `self._storage.add(...)`
directly from `RelayServer` and silently bypassing the write-submission
port. A `Protocol`-typed narrower reference closes that gap for anyone
running the checker — verified directly by deliberately introducing that
exact mistake and confirming mypy caught it (`"EventReader" has no
attribute "add"`), then reverting.

## Decisions made

- **`EventReader` as a `Protocol`, not a new concrete wrapper class.**
  Structural typing means `EventStorage` satisfies it automatically, no
  inheritance or runtime changes needed — the cheapest possible way to
  get the enforcement benefit. A concrete wrapper class was considered
  and rejected: it would've added real runtime code for a purely
  static-analysis-time guarantee.

- **The hook is version-controlled but not automatically active.** This
  was surfaced explicitly rather than glossed over: git hooks are
  per-clone by design, and no repo-side mechanism can force a hook to
  run on every future clone without the clone owner opting in via
  `git config core.hooksPath` (or an equivalent framework like
  `pre-commit`). "Enforce that you cannot commit unless mypy runs" is
  therefore true for this clone from now on, and documented so any other
  clone can opt in the same way — not a guarantee baked into the repo
  itself.

- **A plain shell script, not the `pre-commit` framework.** Only one
  check is being run today; pulling in a whole framework (a new PyPI
  dependency, a `.pre-commit-config.yaml`, its own install step) for a
  single `mypy relay/` call would be more machinery than the problem
  calls for. Worth revisiting if more checks (formatting, linting) get
  added later.

- **`query()` and `submit()` stay on two separately-typed, separately
  injectable references, not merged into one interface/object.**
  Considered giving `RelayServer` a single combined dependency exposing
  both. Rejected: `WriteQueue` (the multi-process write adapter) has no
  storage connection and no sensible way to implement `query()` — a
  combined interface would force either a meaningless stub on it or
  routing reads through the single writer, reintroducing the exact
  bottleneck iteration 037 avoided by keeping reads local under SQLite's
  WAL mode. It would also degrade test fakes: `FakeWriteSubmitter`
  currently implements only `submit()` because that's all its tests
  need; a combined interface would force every write-focused fake to
  also stub out an irrelevant `query()`.

## Verification

- `uv run mypy relay/` — clean (0 errors, 9 files) after the
  `WriteQueue.receive()` fix.
- `uv run pytest` — 79/79 pass, unaffected by any of this.
- End-to-end hook test: staged a file with a deliberate type error
  (`def broken(x: int) -> str: return x`), ran `git commit`, confirmed
  it was rejected with mypy's error message and a non-zero exit code;
  unstaged and removed the test file, confirmed the repo returned to a
  clean state.
- End-to-end `EventReader` test: temporarily added
  `self._storage.add({})` inside `RelayServer._handle_connection`,
  confirmed `mypy` rejected it (`"EventReader" has no attribute "add"`),
  then reverted from a backup copy and re-confirmed a clean `mypy` run.
- End-to-end `WriteSubmitter` test: confirmed a correct implementation
  (`WriteQueue`, whose `submit()` has an extra defaulted `timeout`
  parameter) type-checks cleanly when injected, and a deliberately wrong
  one (non-async, wrong return type) is rejected with a clear error
  naming the exact mismatch.

## Next step

None specific to this iteration — return to iteration 037's next step
(wire `Broadcaster` into `RelayServer` with a background subscribe task).
