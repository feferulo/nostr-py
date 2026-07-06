# 039 — Wire Broadcaster into RelayServer

**Previous commit**: a6cb999

## What changed

- Added `LocalBroadcaster` (`relay/broadcaster.py`), the single-process
  counterpart to `RedisBroadcaster` — backed by an `asyncio.Queue`,
  satisfying the exact same `publish`/`subscribe` shape.
- Added a `Broadcaster` protocol (same pattern as `EventReader`/
  `WriteSubmitter`): `publish(event) -> None`,
  `subscribe() -> AsyncIterator[dict]`.
- `RelayServer` gains an injectable `broadcaster` parameter, defaulting
  to `LocalBroadcaster()`. Both places that used to call
  `_notify_subscribers` directly — ephemeral events, and non-ephemeral
  events once `write_submitter.submit()` reports `stored: True` — now
  call `self._broadcaster.publish(event)` instead.
- `RelayServer.run()` starts one background task
  (`_consume_broadcaster`) that subscribes once and calls
  `_notify_subscribers` for every event received, cancelled alongside
  the websocket server on shutdown.

## Why

`Broadcaster` was built and tested (iteration 037) but never actually
used by `RelayServer` — this iteration closes that gap, completing the
fanout half of the horizontal-scaling groundwork (`write_submitter` /
`StoreEvent` / `WriteQueue` handled the write half in iterations
037-038).

## Decisions made

- **`LocalBroadcaster` gets a real `subscribe()`, not a synchronous
  shortcut.** The first version of this design had `LocalBroadcaster`
  skip straight to calling `_notify_subscribers` from inside `publish()`,
  with `RelayServer` only spawning the background consume task when a
  non-default (Redis) broadcaster was injected. Rejected on review: that
  means `RelayServer` would need to branch on which concrete class it's
  holding, which defeats the point of `broadcaster` being a swappable
  port at all. Backing `LocalBroadcaster` with an `asyncio.Queue` lets
  `RelayServer` run the exact same "always publish, always run one
  background subscribe loop" code unconditionally, regardless of which
  adapter is injected — the difference between single-process and
  multi-process is confined entirely to which object gets constructed.

- **Considered and rejected renaming `LocalBroadcaster`/`RedisBroadcaster`
  to `SingleProcessBroadcaster`/`MultiprocessBroadcaster`.** Two reasons:
  it would introduce a naming inconsistency with the write-side pair
  (`StoreEvent`/`WriteQueue`, named for what they are, not which
  deployment topology uses them), and "Multiprocess" overclaims —
  `RedisBroadcaster` isn't restricted to multi-process use the way
  `LocalBroadcaster` is structurally restricted to single-process (an
  `asyncio.Queue` can't span processes; nothing stops `RedisBroadcaster`
  from being used single-process too).

## Verification

- `uv run pytest tests/relay/test_local_broadcaster.py` — 2/2 pass
  (basic publish/subscribe round trip, FIFO ordering).
- `uv run pytest tests/relay/test_event_broadcasting.py` — 4/4 pass:
  ephemeral events published, stored events published, duplicates not
  re-published, and — the one that actually proves the background task
  works rather than just the publish call sites — an event published
  directly through an externally-held `LocalBroadcaster` reference
  (simulating "arrived from elsewhere") reaches a locally-connected
  subscriber.
- `uv run pytest -q` — 85/85 pass (81 existing + 4 new).
- `uv run pytest -W error::RuntimeWarning -q` — still 85/85, confirming
  no dangling-task warnings from the new background task's
  cancel-and-await in `run()`'s `finally`.
- `uv run mypy relay/` — clean. Verified `RedisBroadcaster` satisfies the
  new `Broadcaster` protocol by constructing a `RelayServer` with one
  injected and type-checking it in isolation.
- End-to-end check against the *real* `RedisBroadcaster` (not just
  `LocalBroadcaster` or a mypy structural check): started a `RelayServer`
  with a real `RedisBroadcaster`, published an event directly through
  that broadcaster (simulating a remote writer), confirmed a
  locally-connected subscriber received it.

## Next step

Both ports (`write_submitter`, `broadcaster`) are now fully wired into
`RelayServer` with working `Redis`-backed alternatives. The remaining
piece from the original horizontal-scaling plan: prove the
writer/connection-handler split works as two real separate OS processes,
before designing the actual multi-process deployment entry point
(`relay/__main__.py`'s `--role writer`/`--role handler`, or similar).
