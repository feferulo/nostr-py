# Development Instructions

These rules govern how this codebase is developed. They apply regardless of
which tool or session is doing the work — Claude in chat, Claude Code, or a
human contributor. If you are an AI assistant working on this repo, read this
file in full before writing or modifying any code.

## 1. Test-driven development is mandatory

No production code is written without a failing test that demands it.

- Write the test first. Run it and confirm it fails, and confirm it fails
  for the right reason (e.g. `ModuleNotFoundError`, not a typo in the test
  itself).
- Write the minimum implementation needed to make it pass. Run the test
  again and confirm it's green.
- Do not add behavior, parameters, error handling, or abstractions that no
  test currently requires, even if they seem obviously needed later. If it
  turns out to be needed, a future test will demand it.
- Refactor only with a green suite, and re-run the suite immediately after.

## 2. Small, organic iterations

The architecture is not decided up front. It emerges from working through
NIP-01 (and later NIPs) one small piece of behavior at a time.

- Each iteration should be small enough to fully explain in a few sentences:
  one new behavior, one new test, one minimal implementation.
- Don't scaffold speculative structure ("we'll probably need a storage
  layer, so let's stub one out") before a test forces the question.
- When a new test reveals that the current design doesn't fit, that's the
  signal to refactor — not a failure of planning.
- At the end of each iteration, briefly state what changed and what
  decisions were made, so the rationale isn't lost (see Rule 4).

## 3. NIP-01 (and the relevant NIP for the iteration) is the source of truth

- The project file `NIP-01` is the spec for the base protocol. Other NIPs
  live at https://github.com/nostr-protocol/nips and should be fetched and
  read before implementing anything they define.
- When a test encodes a rule from a NIP, reference the specific NIP
  requirement in the test's docstring or a comment, so it's traceable later.
- If the spec is ambiguous or silent on something, say so explicitly rather
  than quietly picking an interpretation.

## 4. Architectural decisions are flagged explicitly

Whenever an implementation choice isn't dictated by the test itself
(e.g. "use an async context manager for server lifecycle", "use port 0 for
tests", "store events in-memory vs. on disk"), call it out explicitly as a
decision, with the reasoning, rather than folding it silently into the code.
This keeps the architecture's evolution legible and reviewable.

## 5. Dependency management: uv

This project uses [`uv`](https://docs.astral.sh/uv/) for dependency and
virtual environment management. Do not use bare `pip install` against the
system or a manually created venv — it will drift from `pyproject.toml` and
`uv.lock`.

- Add a runtime dependency: `uv add <package>`
- Add a dev-only dependency (test tooling, linters, etc.): `uv add --dev <package>`
- Install/sync the environment from the lockfile: `uv sync`
- Run anything inside the project's environment: `uv run <command>`

`relay` is declared as an installable package (via a `hatchling` build
backend in `pyproject.toml`) specifically so that `uv run pytest` can import
it as `relay.xxx` without path hacks. When `client/` is added, it will need
the same treatment (see Rule 4 — this is an architectural decision, flagged
here for that reason).

## 6. Project structure

```
nostr-py/
├── INSTRUCTIONS.md      ← this file
├── CLAUDE.md             ← pointer to this file, for Claude Code
├── pyproject.toml        ← project metadata, dependencies, build config
├── uv.lock                ← locked dependency versions (commit this)
├── pytest.ini
├── iterations/           ← one doc per iteration explaining what/why/decisions
├── nostr/                ← shared Nostr protocol primitives (event building, crypto)
├── relay/                ← relay implementation
├── client/               ← client implementation
└── tests/
    ├── relay/            ← relay tests
    └── client/           ← client tests
```

Both `relay` and `client` are declared as installable packages in
`pyproject.toml`. Tests mirror the package layout under `tests/`.

## 7. Running tests

```
uv run pytest tests/ -v
```

`pytest-asyncio` is configured in `auto` mode (see `pytest.ini`), so async
test functions don't need an explicit `@pytest.mark.asyncio` decorator —
though existing tests may still carry it; either form works.

## 8. Keep docstrings current

When modifying a class or function in a way that significantly changes its
behavior or responsibilities, update its docstring to reflect the new state.
A docstring that describes what the code *used to do* is worse than no
docstring at all — it actively misleads readers.

This applies to class-level docstrings (which summarize capabilities),
function-level docstrings (which describe contract and return values), and
module-level docstrings if present. Test docstrings referencing NIP
requirements (Rule 3) should stay accurate as well.

## 9. Commit documentation

When a set of changes forms a well-rounded iteration (new behavior, tests,
and any supporting refactors), commit them to `main` and include a
documentation file in the `iterations/` directory as part of the same commit.

- The filename is a kebab-case slug derived from the commit message,
  prefixed with a sequential number: e.g. `002-event-publishing-and-validation.md`.
- The file contains:
  - **Previous commit**: the full hash of the parent commit, so the chain
    of work is traceable.
  - **What changed**: the new behavior or capability.
  - **Why**: which NIP requirements or project goals motivated it.
  - **Decisions made**: any non-obvious implementation choices and their
    reasoning.
  - **Next step**: where the next iteration naturally leads.
- The commit doc is part of the commit itself (not added after the fact),
  so it cannot reference its own hash.

## 10. Integration testing with nak

[`nak`](https://github.com/fiatjaf/nak) (the nostr army knife) is a CLI
tool used by the Nostr developer community. It can be used for manual
integration testing against the relay — verifying wire-format compatibility
with a real third-party Nostr client.

To run integration tests, start the relay on a fixed port and use `nak`:

```bash
# Start the relay (in a separate terminal or backgrounded)
uv run python -m relay

# Publish an event
nak event -k 1 -c "hello" ws://localhost:9700

# Query events
nak req -k 1 --limit 5 ws://localhost:9700
```

This verifies things the unit tests cannot: real Schnorr signatures from a
different implementation, correct wire format, and end-to-end behavior as
seen by an actual Nostr tool.

## 11. Architectural decisions document

`DECISIONS.md` is a living summary of the project's non-obvious design
choices. It exists so a reader can understand the current architecture
without digging through individual commit docs.

- Update `DECISIONS.md` when a commit introduces, changes, or reverses an
  architectural decision. Not every commit needs an update — only those
  with substantive entries under "Decisions made" in their commit doc.
- Keep entries concise: the decision itself and the reasoning. Full
  history lives in the `iterations/` docs.
- When a decision is reversed or superseded, update or remove the old
  entry rather than appending a contradiction.
