# 027 — Multi-filter OR and multi-condition AND tests

**Previous commit**: 38758c0

## What changed

Added two tests that were identified as missing in the NIP-01
compliance audit:

- Multi-filter OR: a REQ with two filters returns events matching
  either filter.
- Multi-condition AND: a single filter with both `kinds` and `authors`
  returns only events matching both conditions.

Both features were already implemented correctly — these tests close
the coverage gap.

## Why

NIP-01: "multiple filters are to be interpreted as || conditions" and
"multiple conditions are interpreted as && conditions." The code
handled both, but neither had a dedicated test.

## Decisions made

None — test-only change.

## Next step

NIP-01 compliance is now complete. Next: stress tests for performance
baselines.
