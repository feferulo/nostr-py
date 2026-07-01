# 035 — Tag-filtered read stress test, scoped to NIP-01 indexing

**Previous commit**: 805adce

## What changed

`stress/read_throughput.py` now always queries by a single-letter `#e`
tag instead of `authors`. A new `--matches` option (default 50) controls
how many of the `--seed` events carry the target tag value; the rest are
seeded as "noise" events each with their own distinct tag value, so the
query has to pick a small number of matches out of a much larger table
instead of matching everything seeded.

An earlier version of this iteration added a `--filter-by {authors,tag}`
option to compare both paths side by side. That option was removed after
the comparison did its job — see below.

## Why

`EXPLAIN QUERY PLAN` showed `authors` filtering does a full `SCAN events`
(no index on `pubkey`), while `#e` tag filtering uses `idx_event_tags_lookup`,
because NIP-01 explicitly expects relays to index single-letter tag keys
(NIP-01.md:84) — it says nothing about indexing `authors`, `kinds`, `ids`,
or `since`/`until`.

Given that, `authors`'s poor performance isn't a bug to fix with a
non-spec index — it's an accurate measurement of a spec-minimal relay,
which is exactly the kind of finding this project's stress-testing phase
is looking for (see `project_performance_goal` — when does this
architecture need help). Adding indexes NIP-01 doesn't call for would be
picking an interpretation the spec is silent on, which INSTRUCTIONS.md
Rule 3 says to flag explicitly rather than do quietly — and in this case,
the simpler choice is not to do it at all. So the stress script was
simplified to only exercise the query path NIP-01 actually commits relays
to making fast.

The `--matches` option exists because the first version of tag filtering
tagged every seeded event identically, which measured an unrealistic
100%-selectivity query ("give me literally everything"). Real `#e`/`#p`
queries are selective by nature (replies to *one* post, mentions of *one*
user) — a small fraction of a relay's total corpus, not a large one.

## Decisions made

- **Indexes are added only where NIP-01 requires them (single-letter
  tags).** `authors`, `kinds`, `ids`, `since`/`until` stay unindexed by
  design; their performance is measured and documented as-is, not patched
  with additional indexes the spec doesn't call for.

- **The stress script only tests the tag-filtered path**, since that's
  the one path this project has decided to optimize for. Removed
  `--filter-by` rather than keeping both options — a single well-modeled
  query path is more useful here than an unindexed comparison point we've
  decided not to act on.

- **`--matches` models realistic selectivity, not exhaustive matching.**
  Noise events each get their own distinct tag value (not left untagged),
  so `event_tags` grows the way a real relay's would — many distinct `#e`
  values, most matching nothing in a given query.

## Observed results (informational, not the final word — see note)

Across three heavy-load runs (8 connections, 1600 total queries):

| Scenario | Table size | Matched rows | Throughput | p50 | p99 |
|---|---|---|---|---|---|
| `authors` (fresh table) | ~10k | 10,000 (100%) | 26.6 q/s | 291.5ms | 436.1ms |
| `tag`, all-tagged (unrealistic) | ~20.9k | 10,000 (~48%) | 11.6 q/s | 637.3ms | 1303.1ms |
| `tag`, realistic selectivity | ~31.4k | 50 (~0.16%) | 152.7 q/s | 49.8ms | 97.9ms |

At realistic selectivity, tag filtering is ~6x faster than `authors` and
~13x faster than the unrealistic all-matching case, despite running
against the largest table of the three — the index does exactly what it's
for when match count stays small.

## Verification

- `uv run pytest` — all 69 tests pass (stress scripts aren't part of the
  pytest suite; verified manually).
- Ran the simplified script at both small scale (500 seed, 50 matches)
  and heavy load (10k seed, 50 matches): 170-153 q/s, p50 ~11-50ms,
  consistent with the realistic-selectivity row above.

## Next step

None planned on the indexing front — this investigation is closed by
decision, not by further optimization.

A follow-up check on the pre-serialized storage optimization identified
in iteration 032 (skip per-event `json.dumps()` on the read path): that
finding was based on a `--limit 200` scenario. Re-measured here with a
realistic 50-event result set, the query-vs-full-REQ latency gap shrank
from hundreds of milliseconds to single digits (p50 2.5ms query / 6.8ms
req). See the correction appended to iteration 032 — that optimization is
deprioritized for now, since it doesn't address a realistic NIP-01 tag
query's bottleneck.
