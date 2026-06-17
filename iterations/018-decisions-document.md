# 018 — Architectural decisions document

**Previous commit**: 6a7dab1

## What changed

Added `DECISIONS.md` — a living summary of all architectural decisions
made across the project, consolidated from the individual commit docs.

Added Rule 11 to `INSTRUCTIONS.md` establishing the convention: update
`DECISIONS.md` when a commit introduces, changes, or reverses an
architectural decision.

## Why

The commit docs are great for tracing individual decisions in context,
but they're scattered across 17 files. A single document gives a reader
the full architectural picture without digging through history. This
becomes especially important as the project grows toward stress testing
and observability.

## Decisions made

- **`DECISIONS.md` is a living document, not a frozen snapshot.** Entries
  are updated or removed when decisions change, not appended.
- **Not updated on every commit.** Only when a commit has substantive
  decisions. This avoids noise and keeps it a useful reference.

## Next step

Stress tests to establish performance baselines, then Prometheus
observability.
