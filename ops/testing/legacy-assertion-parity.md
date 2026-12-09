# Stage 6 — QA-07 legacy assertion preservation and initial parity audit

The original seven Bash integration/recovery/migration scripts are kept
**unchanged**. `tests/contracts/legacy-assertion-parity.json` pins the exact
Git blob content of each script at the verified development baseline and
records **81 source-verified assertion anchors**: 52 selected assertions across
the seven Bash scripts and 29 inline assertions/guards from the GitHub Actions
workflow. The inventory now links 19 CI assertions for operations reporting, dry-run
alerting, combined monitoring, and completed-order replay rejection to
independent script-level tests. Both the Bash scripts and the CI workflow are pinned to their exact
Git blob baselines. The first 25 runtime-workflow anchors now point to independent
system/browser assertions; the other 27 recovery and migration anchors remain
legacy-only pending their own safe replacement tests. The validator
`scripts/test_legacy_parity.py` fails if a protected script is modified
without review, an anchor disappears, or a proposed target test stops
containing its referenced assertion evidence.

The additional CI anchors cover local-only Compose port binding, BPMN deployment,
Kafka duplicate delivery and dead-letter quarantine, replay rejection, lab
operations reporting, and dry-run alert/monitoring invariants. They are marked
legacy-only: these inline CI checks still run and no independent replacement is
claimed. The validator now protects the workflow source as well as all seven
Bash scripts, and pins repeated identical shell assertions by exact line.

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

- Staff-ID spoofing without signed authorization, and a forged signature:
  independent negative HTTP checks added to AT-09.
- Audit-row UPDATE and DELETE rejection: AT-09 now probes both operations on a
  uniquely identified synthetic audit row, inside rollback-only PostgreSQL
  exception blocks after ownership checks. The original audit row is re-read
  afterward; even an unexpectedly permitted mutation cannot be committed.
- Patient-workflow duration change on appointment acceptance: AT-04 now
  checks the before/after Camunda variable with the legacy two-second
  temporal precondition.
- Certain exact raw HTTP redirects and negative CSRF variants

Of the 52 reviewed anchors, 25 have independent-test candidates pending
runtime and semantic verification, and 27 remain legacy-only. These counts
are inventory states, not coverage percentages. **These are review categories, not coverage percentages.** The
ledger pins the exact original line number for the 27 newly inventoried
recovery/migration assertions, as well as each script's Git blob SHA.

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
