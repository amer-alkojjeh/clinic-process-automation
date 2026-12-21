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

- **62 REVIEW_PENDING**: direct independent integration evidence exists, but
  full assertion-level semantic equivalence is *not* signed off.
- **19 RELATED_ONLY**: unit/mocked evidence does not exercise the same live integration.
- **0 LEGACY_ONLY**: every anchor has some linked evidence.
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

## P-053–P-059: independent readiness evidence

The new `tests/system/scenarios/test_ci_readiness.py` is included in the
existing `system-functional` CI suite. It independently renders normal
development Compose ports from a temporary copy of `docker-compose.yml` and
`.env.example` without touching a developer's real `.env` or starting
another stack. It also checks live PostgreSQL, Kafka, the client login
route, and the three authenticated Camunda process definitions in the
owned, disposable test stack.

The framework tests in
`tests/framework_tests/test_ci_readiness_contract.py` verify fail-closed
handling of invalid Compose configuration, ambient environment override,
unowned stack operations and missing readiness prerequisites.

All seven anchors are now **REVIEW_PENDING**; they are not certified
replacements. The original CI's fixed-port development stack, retry
schedule and credentials differ from the new independent test's ephemeral
stack. See `ops/testing/ci-readiness-equivalence.md` for an exact comparison.

## P-034–P-038: independent synchronous rollback candidate

The existing AT-08 synthetic laboratory scenario now follows its completed
Kafka laboratory order with an independently issued authenticated Camunda
`POST /engine-rest/message` for `LabProcessStartMessage` using the *same*
order and treatment IDs. The check requires exactly one preexisting historic
lab process, the terminal persisted `LAB_WORKFLOW_COMPLETED` state, HTTP
rejection (status >=400), no new historic process and identical persisted
order rows after rejection. It runs only in the ownership-checked disposable
sandbox; the protected Bash regression and application code are unchanged.

P-034–P-038 are moved to `REVIEW_PENDING`, **not** certified equivalent:
the original script executes in the development Compose stack and follows
its own preceding CI workflow. Full equivalence still requires a successful
same-revision CI dual-run and an explicit review of preconditions, timing,
HTTP error semantics and complete database/process side effects.

## P-043–P-047: isolated populated-schema migration rehearsal

The new `scripts/test_flyway_baseline.py` creates a **fresh** owned Compose
project through `test_env` and seeds actual synthetic application data by
executing the existing independent AT-08 laboratory scenario. The test then
snapshots all eight original application table counts, stops only its own
clinic server, drops the Flyway history table inside its own PostgreSQL,
sets `CLINIC_FLYWAY_BASELINE_ON_MIGRATE=true` in its generated private
`test.env`, and recreates only its owned server. It verifies authenticated
Camunda readiness, Flyway versions `0,1,2,3,4,5,6`, and that every
previously populated table has exactly its prior row count.

The `qa07-flyway-rehearsal.yml` workflow executes this independent
rehearsal without editing the protected CI workflow. Ownership and daemon
context are checked before every direct database mutation and container
operation; only newly allocated sandbox resources can be removed. Failure
reports contain no credentials or patient records. The test removes raw
synthetic pytest JUnit XML after evaluating the seed outcome.

P-043–P-047 are **REVIEW_PENDING**, not certified equivalents. Unlike
the existing CI procedure, this test uses another independently owned
Docker stack with synthetic data, so complete semantic equivalence and
same-revision dual-run acceptance must still be demonstrated. The protected
Bash migration script remains active and unchanged.

## P-039–P-042: live Kafka broker outage candidate

The new `scripts/test_live_kafka_outage.py` and independently triggered
`qa07-live-kafka.yml` workflow allocate a fresh disposable stack and seed
an actual completed lab order through AT-08. They capture the real running
clinic-server container ID and the existing DLT end offset, stop only
the owned Kafka broker, prove that the *same* clinic-server stays running
and answers authenticated Camunda queries during the outage, then restart
Kafka and require a further malformed fixture to be quarantined. The
completed order state, one historic BPMN process, and the unchanged
server container are checked after reconnection.

Every Docker operation is guarded by sandbox manifest, daemon-context,
resource-label and Compose-configuration verification. No Kafka consumer
offsets are reset, no persistent environment is accessed and cleanup is
ownership-checked. P-039–P-042 are **REVIEW_PENDING**, not certified
equivalent. Source and runtime preconditions differ from the original Bash
workflow, and the new live job requires its own CI acceptance before
the candidate can count as executed evidence. The legacy script remains
unchanged and active.

## P-030–P-033: independent consumer/broker restart candidate

The new `scripts/test_kafka_broker_restart.py` creates a fresh owned
single-broker Compose stack through `test_env`, seeds a completed lab
workflow using independent AT-08, and requires at least one quarantined
record before the outage (P-030). It stops the owned clinic consumer and
Kafka, restarts Kafka first, and verifies that the dead-letter-topic end
offset remains unchanged (P-031). After restarting the consumer and checking
authenticated Camunda readiness, it publishes a duplicate of the completed
synthetic order followed by malformed input on the same single-partition
topic. A DLT offset increase establishes a processing barrier (P-032).
The laboratory history must still contain exactly one process and the
persisted treatment exactly one completed order (P-033).

The separate `qa07-kafka-broker-restart.yml` workflow waits for the
same-commit isolated live-Kafka workflow to pass before allocating its
own Docker resources. It runs mocked safety contracts and retains an
anonymized summary. No Kafka consumer offset is reset, no developer
resources are mutated, and credentials and raw patient records are excluded.

All four mappings are `REVIEW_PENDING` candidates rather than proven
semantic equivalents. The original CI regression and Bash recovery script
remain active and protected pending explicit evidence-backed parity review.

## P-048–P-052: independently owned queued-order recovery candidate

The new `scripts/test_queued_order_recovery.py` allocates its own randomly
named, ownership-checked disposable Compose stack and creates one synthetic
Teeth Whitening treatment via the same clinic and patient API contracts.
It confirms the patient acceptance and absence of an existing lab row
before stopping Kafka (P-048). With the broker offline, it requires one
durable, unpublished QUEUED laboratory row (P-049), then sends SIGKILL
to its own clinic-server and checks that the exact queued row survives
without a status or identity change (P-050). It restarts Kafka and the
server, waits for the identical laboratory row to become completed
(P-051), and demands exactly one historic lab BPMN process while preserving
a single database order (P-052).

The `qa07-queued-order-recovery.yml` workflow waits for the corresponding
same-commit isolated broker/consumer restart test to succeed before
allocating Docker resources. Its report contains only anonymized check IDs
and failed phases; synthetic credentials or records are not published.
The new independent safety tests cover queue-state and identity invariants.

The original BPMN uses a one-second demonstration timer, so the interval
between accepting the patient request and stopping the broker is short.
The independent rehearsal deliberately preserves the existing Bash script's
precondition and fails if a lab row is already published; a potential
scheduling race remains a review concern, not justification to weaken
the assertion. P-048–P-052 are REVIEW_PENDING candidates and must not be
counted as certified equivalent until same-revision execution and
precondition audit are complete. All protected Bash scripts remain active.

### CI timing and protected workflow note

The primary `verify-clinic.yml` is protected by the QA-07 fitness guard.
Its original job timeouts and assertions are preserved exactly. The
previous CI cancellation at these limits remains a separate unresolved
operational issue. Only the new auxiliary workflow wait bounds were
extended; no passing status is inferred from those limits.

## P-026–P-029: controlled Kafka crash-window rehearsal

The new `scripts/test_kafka_crash_window.py` is an independent candidate
for the four remaining legacy assertion anchors. It runs only in an
ephemeral, randomly allocated, ownership-checked five-service Docker
Compose project. The entrypoint refuses execution unless all four
conditions match: `GITHUB_ACTIONS=true`,
`CLINIC_ALLOW_OFFSET_RESET_IN_CI=1`, the expected GitHub repository,
and the development branch ref. The dedicated workflow supplies the
opt-in only to the destructive rehearsal step, never globally.

The test runs the existing AT-08 synthetic clinic/lab process to persist
one completed order and a malformed Kafka event in its owned sandbox.
It asserts a nonempty input topic and preexisting dead-letter event,
and waits for the `lab` group to commit the original input end offset.
It then sends SIGKILL to only its own clinic server and confirms the
completed lab row survives in PostgreSQL. Only with the consumer
container no longer running, it invokes Kafka offset reset with fixed
arguments `--group lab --topic order-topic --to-earliest --execute`
inside its private broker. The code checks that the committed group
offset decreased; a failed/ambiguous rewind cannot pass.

After restarting the same server, the test waits for the original input
topic offset to be re-consumed and the DLT offset to increase, proving
reprocessing of prior malformed input. It then verifies exactly one
completed laboratory row for the synthetic treatment and exactly one
historic BPMN laboratory process (P-029). Only anonymous check IDs,
execution phase and cleanup results may enter the CI evidence artifact.

The separate `qa07-kafka-crash-window.yml` workflow waits for the
same-commit queued-order recovery run to **succeed** before creating
another private Docker stack. Independent mocked safety contracts verify
the guard, fixed Kafka group/topic, exact partition-offset parsing and
refusal to reset while a consumer is running. The original
`verify-kafka-crash-window.sh` and protected CI script stay active
and unchanged.

All 81 anchors have linked evidence, but 19 are unit-only and **not certified**
equivalents. QA-07 remains INCOMPLETE: live same-revision execution,
failure handling, precondition and side-effect comparisons, and explicit
sign-off are still necessary before any legacy assertions could be
replaced. The protected Bash regressions remain authoritative.

## First-pass per-anchor semantic review

A separate `tests/contracts/qa07-semantic-review.json` records an explicit
source-level note, evidence class, and remaining runtime/parity gate for
each of the 81 protected source anchors. The accompanying
`ops/testing/qa07-semantic-review.md` explains interpretation.
The 19 live CI operational/report/replay anchors P-063–P-081 map only
to mocked unit fixtures and have therefore been assigned RELATED_ONLY.
This is not a reduction in test coverage: it prevents overclaiming
semantic equivalence and keeps the original live CI regression mandatory.
No replacements are authorized and QA-07 remains INCOMPLETE.
