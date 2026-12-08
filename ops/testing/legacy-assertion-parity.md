# Stage 6 — QA-07 legacy assertion preservation and initial parity audit

The original seven Bash integration/recovery/migration scripts are kept
**unchanged**. `tests/contracts/legacy-assertion-parity.json` pins the exact
Git blob content of each script at the verified development baseline and
records an initial **25 source-verified assertion anchors** from
`scripts/runtime-workflow-smoke.sh`. The validator
`scripts/test_legacy_parity.py` fails if a protected script is modified
without review, an anchor disappears, or a proposed target test stops
containing its referenced assertion evidence.

The ledger distinguishes three states:

- `REVIEW_PENDING`: a related new test assertion was located and must undergo
  full contract/negative-path/observability comparison
- `RELATED_ONLY`: a new test covers similar behavior, but the operation,
  endpoint, HTTP contract or verification layer is not identical
- `LEGACY_ONLY`: no independently verified replacement has been established

**None of these states constitutes a signed-off equivalent or authorizes
deletion of a legacy assertion.** The current ledger is an incremental review,
not a complete assertion map; it is intentionally marked
`qa07_completion: INCOMPLETE`.

## Source-backed findings

The confirmed-appointment Python scenario checks negative ownership on
treatment reads and responses. The real browser scenarios cover cookie
attributes, CSRF, appointment form decisions and checkout disclaimers. However,
the legacy Bash checks still provide independently valuable evidence:

- Unsigned/spoofed internal staff identity rejection
- Audit-row UPDATE and DELETE rejection enforced in PostgreSQL
- Appointment-duration change when clinic confirmation is issued
- Certain exact raw HTTP redirects and negative CSRF variants

The seven protected scripts also include Kafka restart/replay, a simulated lost
offset acknowledgement, queued-order survival, rollback and populated Flyway
baselining. These remain the authoritative destructive/recovery tests in the
legacy CI job.

## Local / CI validation

```bash
make test-legacy-parity
# Equivalent:
python3 scripts/test_legacy_parity.py --output tests/reports/legacy-parity.json
```

The CI `sandbox-isolation` job runs this **source-protection** check and
uploads the machine-readable report. The output explicitly separates
`baseline_verdict: PRESERVED` from `qa07_completion: INCOMPLETE`.

A future migration must first extend this ledger to *every* behavioral
assertion and CI-inline integration check, verify the same preconditions,
positive/negative paths, business invariants and side effects under isolated
execution, and collect dual-run results. Only after explicit review may a
specific legacy assertion be removed or its baseline updated. Do not execute
the existing destructive scripts against a persistent developer stack.
