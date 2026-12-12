# Independent Python system-test pilots — Stage 3

**Status:** Implemented pilot scenarios; must be validated against exact-commit CI before accepted.
**Scope:** Synthetic-data, black-box tests only, on a per-run owned disposable Compose environment.
**Runbook:** [Local test runner](local-test-runner.md) · [Disposable stack](disposable-local-test-stack.md)

## Architecture and responsibility boundaries

- `tests/system/framework/clients.py`: authenticated REST adapter for clinic APIs and Camunda read queries; generated internal token and signed staff assertions (same actual HMAC contract as the application).
- `tests/system/framework/database.py`: **read-only**, fixed SQL lab-order inspection through verified disposable Compose. Arbitrary SQL is intentionally not exposed.
- `tests/system/framework/workflow.py`: per-test synthetic patient/treatment factory, business action driver and bounded condition-based waiting; business expected values belong to scenarios.
- `tests/system/conftest.py`: pytest fixtures, ownership/daemon checks and generated secret loading. Tests fail when `CLINIC_TEST_RUN_ID` is missing or not owned.
- `tests/system/scenarios/`: independently executable black-box appointment and laboratory tests.
- `scripts/test_runner.py system`: test selection, creation/readiness of isolated Compose stack, pytest invocation, evidence collection and verified cleanup. It does **not** enable Kafka offset resets or legacy schema-dropping tests.

## Local prerequisites and execution

Python 3.10+ and Docker Compose 2.24.4+ are required. On Windows use WSL2/Docker Desktop as described in the existing runbook. Install the pinned pytest dependency into a Python virtual environment (do not mix project dependencies with global Python):

~~~bash
python3 -m venv .venv
. .venv/bin/activate
python3 -m pip install -r tests/requirements-system.txt
python3 scripts/test_runner.py doctor --scope system
python3 scripts/test_runner.py system --test test_appointment.py
python3 scripts/test_runner.py system --test test_lab_order.py
python3 scripts/test_runner.py system
# Or: make test-appointment / make test-lab / make test-system
~~~

Each invocation starts its **own** disposable stack and generates independent synthetic patient data. Tests can also inspect a previously created, ownership-checked sandbox via `--run-id RUN_ID` without deleting it. `--preserve-on-failure` retains a newly owned sandbox for manual diagnosis; stop it with `python3 scripts/test_env.py stop RUN_ID`.

The new `make test-all` now includes the two system pilots after all existing Java and Python unit suites. It remains **non-destructive** and does not replace the legacy sequential Bash integration/recovery job.

## Verified source contracts and scenario coverage

**AT-04, `test_appointment.py`:** create one patient and its BPMN process, request a routine appointment, assert clinic review and confirmation tasks, sign staff review/decision, observe patient confirmation correlation, reject non-owner read/response, accept the appointment, and verify persisted API state plus patient/clinic process variables.

**AT-08, `test_lab_order.py`:** create a separate patient with a Teeth Whitening appointment three minutes in the future; verify no premature lab order **before patient acceptance**; then confirm acceptance and wait (bounded) for one durable `LAB_WORKFLOW_COMPLETED` lab order via the real clinic BPMN/Kafka path. Verify treatment description, unspecified product ID, publication/completion timestamps, exactly one lab Camunda process, clinic process completion, no second clinic review and still-confirmed patient treatment.

**Timing distinction from the verified BPMN:** the clinic process has a `TimerCatchEvent_Wait1Sec` configured to `PT1S`; its simulated special-treatment/lab path can complete **before** the appointment time. The patient's separate `${duration}` timer governs the later feedback sequence. The system pilot therefore usually completes quickly, not after three minutes. The test exercises the real running model without timer mocks; it does **not** claim physical laboratory fulfilment, real product ordering or shipment.

## Migration and coverage parity policy

The current `scripts/runtime-workflow-smoke.sh` and six recovery/migration Bash scripts remain untouched. Existing CI continues to execute all of them. These pilots cover **selected corresponding assertions only**.

Not yet migrated: browser session/cookie and CSRF checks, alternative appointment paths, staff account lifecycle, full notifications/feedback/checkout paths, Kafka DLT/restart/offset replay and populated Flyway migration rehearsal.

Before removing any legacy check, perform assertion-level parity including negative-path coverage and state consistency. A passing pilot does not establish full regression equivalence.

## Developer review and observability

Test artifacts under ignored `tests/reports/<run>/` include: `summary.json`, `observations.txt`, `system-pytest.log`, `system-junit.xml`, and sanitized `sandbox-services.log` on failure. CI uploads these with seven-day retention. Credentials are never intentionally logged; known generated development secrets are redacted during collection. Failures are not silently retried by the runner. Waiters poll for observed state up to explicit deadlines and report the last observation on timeout.

## Architectural acceptance criteria

1. A direct `--test test_appointment.py` run passes from a fresh disposable stack.
2. A direct `--test test_lab_order.py` run passes independently without relying on the appointment test.
3. Both pilots pass together without sharing synthetic patient/treatment IDs or relying on `/tmp/clinic-ci-*`.
4. The runner rejects invalid selectors before Docker allocation and refuses unowned resource access.
5. The existing CI jobs still pass unchanged, and the new pilot CI job passes at the exact same commit.
6. On failure, JUnit XML and sanitized diagnostics persist outside the deleted disposable environment.

**Stage 4 extension:** [Independent functional system coverage](system-functional-expansion.md) adds alternative decisions, notifications, staff authorization and feedback/checkout tests. The original Stage 3 pilots remain intact. Complete assertion parity, browser tests and controlled recovery are later milestones; retain all Bash regression coverage until verified.
