# 017 — Relay __main__ entry point

**Previous commit**: ba7640b

## What changed

Added `relay/__main__.py` so the relay can be started with:

```bash
uv run python -m relay
```

This starts the relay on `ws://localhost:9700`.

Updated README.md and INSTRUCTIONS.md to use the simpler launch command
instead of inline Python scripts.

## Why

A `__main__.py` is the standard Python way to make a package executable.
The inline script was cumbersome to type and easy to get wrong.

## Decisions made

- **Hardcoded host/port (`localhost:9700`).** No CLI argument parsing —
  no test demands it. If configurability is needed, a future test or
  real usage will drive it.

## Next step

NIP-11 (relay information document), additional NIPs, or persistence.
