# QA-07 — first-pass assertion-level semantic review

**Reference revision:** `5b5173ddcff910de307523fabfd5234350b90fbd`
**Audit type:** source comparison, not a signed equivalence determination.

## Scope and evidence tiers

`tests/contracts/qa07-semantic-review.json` contains **81 individually identified
source-level findings**, anchored to the seven original Bash scripts and the
protected `verify-clinic.yml` GitHub Actions workflow. Each entry records
the original assertion, the independent target, its linked evidence excerpt,
one concrete comparison finding, and an outstanding validation gate.

| Tier | Anchors | Interpretation |
| --- | ---: | --- |
| `REVIEW_PENDING` | 62 | Independent browser/system/rehearsal check exists, but full equivalence remains unproved. |
| `RELATED_ONLY` | 19 | A relevant mocked/unit check exists, but it does not exercise the original live integration. |
| `LEGACY_ONLY` | 0 | All 81 source anchors have at least related evidence. |
| Certified replacements | **0** | Original assertions cannot be deleted or weakened. |

These are 81 **selected source assertions**, not a claim that the project
has only 81 requirements, nor a percentage of application quality.

## Source-level findings requiring follow-up

1. **P-063–P-064 — dead-letter replay guard.** The original CI invokes
   `replay-lab-dead-letter.py` against the real populated Compose stack,
   checks exit status, and greps actual CLI output. The mapped test mocks
   the source reader and persisted-order accessor and asserts a Python
   exception. That is useful unit evidence, not equivalent live evidence.

2. **P-065–P-069 — operations report.** The original workflow inspects
   real PostgreSQL/Kafka metrics. The mapped unit tests supply fabricated
   counts/offsets/lag through mocks. Re-run the actual CLI against the
   independent owned stack and compare every live metric.

3. **P-070–P-074 — alert dry-run.** The original workflow passes its
   live operations report to the CLI and checks no events, no state file,
   and no lock file. The unit test operates on a synthetic JSON snapshot
   and mocks delivery. A live end-to-end no-side-effect check is missing.

4. **P-075–P-081 — combined monitoring.** The original CI invokes
   `lab-ops-check.py` with real database/broker values; the mapped tests
   mock both subprocesses. End-to-end collection, status propagation,
   and no-network/no-state side effects still require independent proof.

5. **P-026–P-029 — crash-window replay.** The independent rehearsal
   deliberately rewinds the inactive synthetic Kafka group. It has a
   stricter CI/repository/branch authorization guard and checks Docker
   project ownership. Confirm the rewind, replay barrier, final row, and
   historic BPMN process on the **same revision** as the legacy script.

6. **P-034–P-038 — lab rollback.** Source checks target the same
   completed-order failure mode, but compare a direct Camunda correlation
   with the legacy Bash request. Audit the exact failure preconditions,
   emitted HTTP code, transaction rollback, and complete persistent state.

7. **P-043–P-047 and P-053–P-059 — environment differences.**
   The legacy workflow uses its development Compose stack while independent
   rehearsals use randomly owned test Compose projects. Compare migration
   history, resource isolation, published ports and readiness outcomes.

8. **P-048–P-052 — one-second BPMN timing.** The independent queued-order
   rehearsal must stop Kafka after confirmed treatment but before the
   simulated lab timer publishes. Preserve this race-sensitive precondition;
   an assertion that begins after publication is not equivalent.

9. **P-001–P-025 and P-060–P-062 — request and workflow checks.**
   Existing browser/system scenarios provide direct candidates for
   authentication, CSRF, audit immutability, workflow states, notification,
   checkout and Kafka duplicate quarantine. Match each target's actor,
   synthetic fixture, request path, timing, response and state mutation
   with the original protected source before approving parity.

## Acceptance gates for each anchor

**Do not certify** an anchor until all of these are recorded:

- The original source SHA and exact assertion line are unchanged.
- The independent check actually executes, with test/CI evidence linked
  to the identical revision as the legacy run.
- Same actor/role, request or Kafka command, fixture and preconditions
  (including failure injection) are demonstrated or differences justified.
- The same observable result and persisted side effects are asserted.
- Cleanup, ownership and absence of unexpected external side effects pass.
- Any flaky timing, retry or cross-environment discrepancies are resolved.
- An explicit human approval records the asserted equivalence and permits
  changes to protected legacy coverage; no automatic removal is allowed.

## CI dependency ordering

Auxiliary CI gates must require upstream **completed:success** rather
than merely **completed**. Otherwise a failed primary integration run
could be followed by an independently green rehearsal and create false
confidence. The primary `verify-clinic.yml` remains byte-for-byte
protected. A green auxiliary run never certifies a legacy assertion.

## Next work

First obtain a fully successful same-commit primary regression and all
five isolated rehearsals. Then close the 19 unit-only differences with
independent live CLI tests on a test-owned stack; subsequently compare
all remaining candidate preconditions and postconditions one by one.
Do not merge or delete legacy assertions as part of this first-pass review.
