# Test framework architecture — RFC 1

**Status:** Proposed architecture, not implemented
**Repository baseline:** fix/verified-defects-2026-12-07 @ 1589780a20620d01632d7649cece17ca27f81c8c
**Scope:** Development/demo test infrastructure; synthetic data only
**Companion documents:** [Existing test inventory](existing-test-inventory.md), [ADR-0001](adr-0001-testing-boundaries.md), [ADR-0002](adr-0002-disposable-test-environments.md)

## 1. Purpose and evidence

Establish a maintainable, extensible, locally runnable and debuggable verification system while preserving the tests already running successfully in GitHub Actions. A green build confirms only the scenarios actually executed; it is not acceptance of untested functionality or production/clinical readiness.

Verified at the baseline:
- Java 17 Maven verify for clinic-server and clinic-client; JUnit / Spring tests are in their existing module-level src/test/java trees.
- Four Python unittest files under scripts test the operational-report, alert, combined-check and controlled-DLT-replay utilities.
- Seven Bash integration/recovery/migration scripts use real HTTP calls, Docker Compose, PostgreSQL, Kafka and Camunda. The main runtime-workflow-smoke.sh is 690 lines.
- .github/workflows/verify-clinic.yml defines server-tests, client-tests and compose-runtime. Its last run at the baseline succeeded: https://github.com/amer-alkojjeh/clinic-process-automation/actions/runs/48086427596.
- No dedicated tests/system package, pytest configuration, Playwright suite, common local test runner or CI artifact uploader exists in the inspected tree.

**Not yet proven:** local execution of the full CI sequence on a developer machine; independent execution of its dependent runtime cases; destructive-recovery safety outside CI; browser E2E; functional requirement traceability.

## 2. Scope and non-goals

The framework verifies the *implemented demonstration*, including synthetic patient, staff, workflow, laboratory, invoice-draft and notification behavior. It must not generate real clinical records or run against production systems.

This RFC does not implement business features, change their expected behavior, migrate Camunda, select an external email/payment/laboratory provider, authorize merging to main, or certify healthcare production readiness. It does not declare proposed test cases to have passed.

## 3. Logical architecture and responsibility boundaries

~~~mermaid
flowchart TD
    REQ["Requirements, acceptance contracts, invariants"] --> SC["Scenario suites"]
    DEV["Local developer CLI"] --> ORCH["Test runner / orchestration"]
    CI["GitHub Actions"] --> ORCH
    ORCH --> PRE["Preflight, environment ownership, readiness"]
    ORCH --> JAVA["JUnit unit/component/contract tests"]
    ORCH --> OPS["Existing Python unittest utility tests"]
    ORCH --> SC
    SC --> API["Python pytest system/API scenarios - proposed"]
    SC --> WEB["Real-browser scenarios - proposed"]
    SC --> RES["Isolated resilience/migration scenarios - proposed"]
    API --> SUPPORT["Fixtures, clients, assertions, waiters, evidence"]
    WEB --> SUPPORT
    RES --> SUPPORT
    SUPPORT --> SUT["Disposable clinic-client / clinic-server / Camunda / PostgreSQL / Kafka"]
    PRE --> SUT
    JAVA --> REPORT["JUnit XML, sanitized diagnostics, coverage and traceability"]
    OPS --> REPORT
    SUPPORT --> REPORT
    REPORT --> GATE["Explicit acceptance gate; failed/skipped/untested are distinct"]
~~~

**Rules:**
1. **Java / JUnit** owns internal business rules, validation, security and component/process contracts. Keep existing Maven test source as the authority for Java behavior.
2. **Python / unittest** continues to test existing operational scripts; it need not be rewritten merely to use pytest.
3. **Python / pytest (proposed)** owns black-box system/API scenarios and cross-component invariants. Test scenarios express business actions and expected results, not raw curl, SQL and Kafka shell syntax.
4. **Playwright (proposed)** owns actual browser interactions. Tooling language is a later documented decision; do not count curl/HTML checks as browser coverage.
5. **Adapters** implement external communication and protocol details (clinic REST, Camunda REST, Kafka, PostgreSQL, controlled Docker operations). A new adapter is justified by a real protocol boundary/substitution benefit; avoid one-interface-per-trivial-helper overengineering.
6. **Fixtures** own synthetic identities, per-run state, prerequisite creation and teardown. No scenario depends on records produced by a different test in an earlier CI step.
7. **Assertions / waiters** own the cross-system invariants, bounded polling and consistent expected/actual reporting. No unbounded waits, blind success retries or duplicated Java pricing/authorization logic.
8. **Bash** remains a thin local environment/CLI helper; do not keep large business-scenario suites split between Bash and Python indefinitely.
9. **Docker Compose** owns disposable environment lifecycle; **GitHub Actions** chooses jobs, enforces timeouts and preserves evidence. Both invoke the *same* test entrypoints as developers.

Dependency direction: scenarios -> reusable test APIs -> protocol adapters -> system under test. Infra management does not depend on specific business scenarios; business scenarios must not import Docker/psql process invocation details. Reusable adapters must not contain appointment/clinic business assertions.

## 4. Isolation and destructive-operation safety — mandatory first

The existing docker-compose.yml assigns fixed container_name values and fixed published host ports; the integration workflow also shares state through /tmp/clinic-ci-* files. It is unsafe to repurpose the current default Compose project for arbitrary local recovery tests.

Before implementing local system/recovery execution:
1. Provide a **test-only Compose configuration** with test-owned services, dynamically assigned/non-conflicting host ports where needed, independent network and ephemeral PostgreSQL/Kafka volumes. Remove or override fixed container_name for test instances after proving this does not change application behavior.
2. The runner must generate a unique run ID, Compose project identifier, generated test credentials and a private run directory, rather than sourcing or modifying a developer's existing .env. Keep generated secrets and reports out of Git.
3. Store an environment-ownership manifest and verify actual Docker labels, project identity and associated resource IDs before every stop, kill, schema-drop, offset-rewind or volume-removal operation. Refuse on mismatch, uncertainty or a non-test target. Human-supplied environment flags alone do **not** establish ownership.
4. The runner may clean up **only** containers, networks and volumes it created. Collect sanitized failure evidence before cleanup; support an explicit preserve-for-debug mode that clearly identifies retained resources.
5. Destructive resilience/migration tests must also require an explicit operator opt-in, execute **only** in a disposable sandbox, and fail closed. Keep the existing crash-window script's GITHUB_ACTIONS/CLINIC_ALLOW_OFFSET_RESET_IN_CI restriction until a different guard has been implemented and verified; never spoof GITHUB_ACTIONS to enable it locally.
6. The populated-schema rehearsal currently drops public.flyway_schema_history and edits .env. Its replacement must operate on a disposable migrated fixture and test-specific configuration only. Never run the existing script against a database to be retained.
7. Test fixtures use synthetic identifiers and data; all outputs must redact session cookies, internal tokens, staff signing secrets, credentials and any unintended personal data.

## 5. Proposed repository boundaries

~~~text
clinic-client/src/test/java/        # retain JUnit / Spring client checks
clinic-server/src/test/java/        # retain JUnit / Spring server checks
scripts/test_lab_*.py               # retain operational utility unit tests
scripts/lab-*.py                    # retain operational commands
scripts/verify-*.sh                 # legacy integration checks; migrate incrementally
tests/
  contracts/                       # requirement IDs and evidence mapping
  framework/
    clients/                       # typed REST / Camunda / Kafka / DB interfaces
    fixtures/                      # data factories, per-test ownership, cleanup
    assertions/                    # business, BPMN and persistence invariants
    waiters/                       # bounded eventual-consistency checks
    runtime/                       # safe Compose ownership and fail-closed controls
    evidence/                      # scrubbed failure collection
  system/                          # pytest black-box functional scenarios
  browser/                         # actual browser acceptance
  resilience/                      # destructive isolated crash/recovery
  migrations/                      # ephemeral schema upgrade rehearsals
  framework_tests/                 # test the test framework itself
  reports/                         # ignored local outputs
ops/testing/                       # specifications, inventory and ADRs
.github/workflows/verify-clinic.yml
~~~

This is a **target layout**, not a claim that the tests/ tree or proposed commands exist yet. Use a single pinned, reproducible Python dependency mechanism selected in a follow-up ADR; introduce pytest/Playwright dependencies only when their suites are implemented.

## 6. Contracts for test cases and execution

A scenario contract must specify: stable ID, linked requirement/source evidence, suite, purpose, controlled prerequisites, input, actions, expected external observations, database/BPMN/Kafka invariants, timeout, allowed side effects, environment class, cleanup and evidence.

Example contract for current appointment confirmation (illustrative, verify exact expected variables against BPMN before encoding):
- Setup: synthetic patient, clinic staff actor and fresh appointment in a disposable stack.
- Act: patient submits; clinic reviews/confirms; patient accepts.
- Assert: authorized API states, persisted treatment status and correlated patient/clinic process transitions agree.
- Fail: output the scenario ID, actual/expected values, correlation identifiers, relevant sanitized logs and state snapshots.

Run statuses are **PASSED, FAILED, ERROR, SKIPPED and NOT_RUN**. A skipped or unexecuted requirement is never green by inference. Test execution must distinguish assertion failures, environment/setup errors and framework errors.

Initial invocation contract (commands proposed, not implemented):
- make test-unit — both Maven verify modules plus existing Python unittest utilities.
- make test-system TEST=... — one independent black-box pytest scenario in an owned test stack.
- make test-browser TEST=... — browser suite in an owned test stack.
- make test-recovery TEST=... — explicit opt-in and verified disposable owner.
- make test-all — documented non-destructive regression suites; destructive cases run only with separate authorization.
- make test-report — inspect artifacts from the chosen run, preserving local debug output.

Windows support: WSL2 + Docker Desktop with POSIX shell, Java 17, Maven and Python is a *proposed tested target*. Native Git Bash parity must not be asserted before verification.

## 7. CI parity, debugging and reporting

CI is an orchestration consumer of the same versioned commands as local developers; it must not contain separate inline business assertions that only run on GitHub. Preserve exact-revision validation, PR triggers, and read-only GitHub token permissions.

Every run should create an isolated run directory containing:
- junit.xml / suite result JSON with test ID, duration, attempt, outcome and code revision;
- sanitized diagnostics on failure: request/response metadata, status snapshots, Camunda history, Kafka offsets, container logs and browser screenshots when applicable;
- environment manifest with no secret values, exact container/image identifiers and configuration fingerprints;
- a requirement-to-test traceability report distinguishing untested/skipped/failed/passed.

Use per-run directories and artifact upload with appropriate retention; never use fixed global /tmp files for cross-scenario state. Capture evidence before Docker cleanup. Preserve failed evidence when requested without retaining a dangerous test stack by default. Local IDE debug access, breakpoints and targeted reruns are acceptance requirements.

## 8. Architectural fitness and acceptance gates

| ID | Architecture fitness criterion | Required evidence |
| --- | --- | --- |
| QA-01 | A single named system scenario runs from a fresh local checkout without preceding unrelated tests | Targeted local invocation and matching result |
| QA-02 | Five clean repetitions yield the same business outcome and no leaked test resources | Run summaries and post-run resource inventory |
| QA-03 | Two concurrent non-destructive runs do not share ports, database state, Kafka offsets or file paths | Parallel execution test |
| QA-04 | Cleanup/kill/migration/offset-reset against an unowned Compose project is refused before mutation | Negative framework self-tests |
| QA-05 | Aborted and failing tests preserve useful sanitized diagnostics; cleanup touches only owned resources | Injected failure/interrupt self-tests |
| QA-06 | The same selected tests and assertions run locally and in CI | Command equivalence and exact-revision CI result |
| QA-07 | Existing 26 Java test classes, four Python utility test files and seven integration Bash scripts retain their proven assertions until equivalent replacements pass | Assertion-level inventory and dual-run parity record |
| QA-08 | Every agreed requirement has a mapped test and explicit PASSED/FAILED/SKIPPED/NOT_RUN status | Versioned contract coverage report |
| QA-09 | API protocol/tool changes are localized to adapters; scenario actions/assertions remain stable | Reviewed representative adapter-change exercise |
| QA-10 | No test report, CI artifact or logs expose secrets or real patient data | Automated redaction checks plus manual review |
| QA-11 | No destructive test can run against the normal local developer environment by default | Local fail-closed negative checks |

These are **target acceptance gates**. None is automatically satisfied by the green CI baseline.

## 9. Ordered implementation and rollback gates

0. **Inventory first**: enumerate each existing assertion and its inputs, runtime dependencies, side effects, evidence and claimed requirement. Keep current CI untouched.
1. **Safety first**: test-only Compose, ownership manifests, isolated config, controlled ports, cleanup and negative destructive-action checks. Validate local and CI side by side.
2. **Runner**: implement local preflight and common entrypoints; reuse existing Maven/unittest tests before introducing new frameworks.
3. **Pilot Python pytest**: implement reusable API/Camunda/PostgreSQL adapters, fixtures, assertions and bounded waits; migrate **appointment confirmation** and **laboratory completion** with the existing Bash scenarios still executing.
4. **Coverage parity**: migrate other non-destructive Bash business scenarios only after assertion-level dual-run equivalence; delete legacy assertions only after proof and code review.
5. **Restricted recovery/migrations**: isolate stop/kill/Kafka replay and schema baseline scenarios, add ownership negative tests, then permit local invocation without spoofing CI.
6. **Browser + quality gates**: actual browser scenarios, artifact uploads, requirement traceability, architecture fitness and framework self-tests.
7. **Final verification**: targeted local tests, repeatability, parallel-isolation test, green GitHub Actions for exact branch HEAD, human review. Keep main unchanged until explicit merge authorization.

**Stop rule:** if a new suite drops a verified assertion, leaks resources, bypasses destructive-test protection or becomes CI-only, retain the previous suite and mark the migration incomplete. Do not mask failures with unconditional retries.

## 10. Decision log and implementation status

- Testing language boundaries: proposed, recorded in ADR-0001.
- Disposable environment ownership and restricted destructive tests: proposed, recorded in ADR-0002; required prior to implementation.
- Pytest/Playwright packaging, test-specific Compose configuration, clock control and coverage tooling: implementation choices to be validated through pilot tests and recorded before adoption.
- Current baseline test inventory: [existing-test-inventory.md](existing-test-inventory.md).
- Application and release readiness are tracked independently in [integration-readiness.md](../integration-readiness.md).

**Implementation status:** Stage 1 implements a disposable Docker environment; Stage 2 implements the common local/CI runner; Stage 3 adds [pytest pilots](system-test-pilots.md); Stage 4 adds the [independent functional expansion](system-functional-expansion.md); Stage 5 introduces the [real Chromium browser suite](browser-acceptance.md). Full Bash assertion parity, cross-browser/accessibility acceptance, local destructive recovery controls and complete requirement traceability are **not implemented**. Earlier inventory figures describe the *original baseline*, not the current Stage 4 code.
