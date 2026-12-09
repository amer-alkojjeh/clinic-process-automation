# Stage 6 — QA-07 incremental assertion parity

## Protected source inventory

The **original seven legacy Bash scripts and the GitHub Actions workflow**
remain unchanged and authoritative. `scripts/test_legacy_parity.py` pins
the Git blob SHA of all eight source files and records 81 individually
located, source-backed assertion anchors in
`tests/contracts/legacy-assertion-parity.json`: 52 Bash and 29 CI-inline.
The validator fails closed on unreviewed changes to a protected source, a
missing anchor, or missing linked test evidence.

After this increment:

- **47 REVIEW_PENDING**: test evidence has been located and/or added, but
  full assertion-level semantic equivalence is *not* signed off.
- **34 LEGACY_ONLY**: no independent replacement is established.
- **0 certified replacements**: removal of any legacy assertion remains
  unauthorized.

These are reviewed anchor counts, not proportions of all requirements or
claims about full behavioral equivalence. QA-07 remains **INCOMPLETE**.

## New independent Kafka checks (P-060 / P-061 / P-062)

The existing AT-08 synthetic laboratory test is extended on its **owned,
ephemeral Compose stack only**:

1. Finish one genuine synthetic laboratory order and verify exactly one
   persisted row and one Camunda lab-process history entry.
2. Require the Kafka input topic to have exactly one partition, then replay
   the same completed order as a second message, using a fixed console-producer
   command with a JSON payload passed only as positional data.
3. Produce the fixed malformed fixture `{not-json` on that input topic,
   then consume **one exact payload** from the dead-letter topic.
4. Only after observing quarantine, re-read PostgreSQL and Camunda to verify
   the order remains `LAB_WORKFLOW_COMPLETED`, no second order was stored,
   and no second laboratory process was started.

Using the single input partition makes the quarantine observation a more
meaningful processing-order barrier than an arbitrary fixed sleep.
The independent test adds **no Kafka offset rewinds, container restarts,
manual migrations, persistent-volume removal or external services**.
Ownership, project labels, Docker daemon identity and private environment
are verified by `test_env` before each Kafka operation. Pure framework
self-tests reject invalid IDs, unauthorized stacks and multi-partition
assumptions without starting Docker.

The CI-inline assertions for these same behaviors remain active and
unchanged. A common green run provides independent execution evidence,
but a formal assertion-by-assertion equivalence assessment is still required
before any Bash/CI assertions could be removed.

## Prior candidate tests

Existing reviewed candidates include staff authorization signing and
spoofing rejection, append-only audit UPDATE/DELETE prevention, patient and
clinic CSRF rules, appointment process duration, notifications and ownership.
Nineteen CI operational assertions also have independent *unit-level*
candidates for reports, dry-run alert dispatch, monitoring and completed-order
replay refusal. Unit-level candidates **do not** replace their live
integration counterparts.

The still-authoritative legacy scripts test Kafka crash windows, offset
recovery, broker failures, queued order recovery, synchronous rollback and
Flyway population/baselining. None is automatically safe to execute against
a persistent developer stack.

## Execution

```bash
make test-legacy-parity
make test-framework
make test-server
```

The live Kafka additions execute with the independently selected AT-08
scenario or the full system suite through the existing disposable runner:

```bash
make test-lab
```

The GitHub workflow executes the full system suite and QA-07 preservation
check and uploads logs/JUnit evidence. Full QA-07 acceptance requires all
remaining relevant assertions to be inventoried, reviewed for equivalent
preconditions and effects, and dual-run under explicitly owned test
environments. Local Windows/WSL2 execution remains separately unverified.
