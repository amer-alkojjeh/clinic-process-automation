# Stage 4 — Independent functional system coverage

**Status:** Implemented on the development branch; verify the exact-commit CI run before accepting the milestone.
**Based on:** `scripts/runtime-workflow-smoke.sh`, the clinic REST controllers, DTOs, service implementations and BPMN at the Stage 3 baseline `cba164a`.
**Safety:** All new cases run only in the owned, ephemeral Compose stack; no real patients, payment processing, email sending or destructive Kafka actions.

## Architecture additions

The Stage 3 fixture/API design remains intact:

- `tests/system/framework/workflow.py` adds optional clinic proposals, feedback submissions, invoice reads, notification listing and read tracking. It contains **actions**, not expected outcomes.
- `tests/system/framework/clients.py` handles deliberate HTTP 401/403/404/409 responses as status contracts even if the servlet returns HTML rather than JSON; Camunda history variables are read through a reusable adapter.
- `tests/system/framework/database.py` exposes **read-only, fixed SQL queries** for invoice counts, feedback rows, notification state and attributed clinic audit evidence. Numeric IDs and enum-like values are validated before SQL interpolation; the sandbox's Docker ownership is rechecked on every DB query.
- `tests/framework_tests/test_stage4_framework.py` verifies those boundaries without starting Docker or sending HTTP requests.

The new scenarios create their own synthetic data. They do not read another test's IDs, use `/tmp/clinic-ci-*`, or require the original sequential Bash smoke.

## New independent scenarios

| Test ID | File | Source-grounded assertions | Legacy scope intentionally retained |
| --- | --- | --- | --- |
| AT-05 | `test_alternatives.py::test_patient_accepts_alternative_appointment` | Clinic review/alteration task, proposed date, patient ownership rejection, acceptance, BPMN acceptance/decline state, attributed audit | Browser clinic/patient views and CSRF |
| AT-06 | `test_alternatives.py::test_patient_declines_alternative_and_cannot_reopen` | Rejected alternative closes both processes, historic decline, no draft invoice, duplicate response HTTP 409, attributed audit | Browser route checks |
| AT-07 | `test_notifications.py` | Unique unread clinic-decision notification, ownership-enforced read, durable read timestamp, idempotent read, no external email request | Rendered portal notifications and CSRF |
| AT-09 | `test_staff_security.py` | Internal API token, signed clinic actor, administrator vs staff authorization, creation/authentication/disable/re-enable, credentials absent from DTO, audit attribution | Browser session invalidation, login/logout, audit append-only trigger and detailed CSRF checks |
| AT-10 | `test_feedback_checkout.py` | Real appointment feedback timer, no early/duplicate/wrong-owner feedback, completed treatment, persisted feedback, finished processes, draft USD 30/3/27 financial snapshot, owner-only invoice, unique feedback notice and read tracking | Rendered checkout disclaimer, patient dashboard/notifications HTML, browser CSRF |

Previously introduced AT-04 (confirmation) and AT-08 (Kafka simulated lab) remain active. `test_alternatives.py` contains **two separately runnable tests**; Stage 4 adds five new test functions across four files.

**No full parity claim:** In particular, the Bash suite still checks cookie attributes, CSRF, browser views, individual staff sessions, Kafka recovery/DLT and populated Flyway migrations. These tests are preserved in the legacy `compose-runtime` CI job until equivalent coverage exists elsewhere.

## Local developer commands

First install the pinned Python dependency within a Python 3.10+ virtual environment and use Docker Compose >=2.24.4:

~~~bash
python3 -m venv .venv
. .venv/bin/activate
python3 -m pip install -r tests/requirements-system.txt
python3 scripts/test_runner.py doctor --scope system

# Independently runnable, with each invocation getting a new disposable stack:
python3 scripts/test_runner.py system --test test_alternatives.py
python3 scripts/test_runner.py system --test 'test_alternatives.py::test_patient_declines_alternative_and_cannot_reopen'
python3 scripts/test_runner.py system --test test_notifications.py
python3 scripts/test_runner.py system --test test_staff_security.py
python3 scripts/test_runner.py system --test test_feedback_checkout.py

# All Stage 3 + Stage 4 cases in one test-owned stack:
make test-system
~~~

The feedback scenario exercises the actual `${duration}` BPMN timer and can take several minutes; it uses condition-based polling with a bounded 270-second deadline. `--preserve-on-failure` allows local diagnosis of a failed owned stack. Invoke `python3 scripts/test_env.py stop RUN_ID` after inspecting evidence.

Outputs are written to ignored `tests/reports/<run>/`: `summary.json`, `system-junit.xml`, `system-pytest.log` and sanitized container diagnostics on failure. CI uploads these artifacts.

## Assertion-level legacy coverage inventory

| Bash section | Source lines at baseline | Coverage migrated | Coverage still owned by Bash |
| --- | --- | --- | --- |
| Patient/clinic confirmation | 392–457 | AT-04 plus AT-07 | Browser session, audit parity and CSRF |
| Alternative accepted | 459–485 | AT-05 API status, tasks and audited variables | Browser decision forms |
| Alternative declined | 487–511 | AT-06 process termination, zero invoice and 409 | Browser decision forms |
| Special laboratory | 514–530, 631–676 | AT-08 Kafka/BPMN/SQL completion | Kafka negative-path/recovery and certain timing/notification checks |
| Feedback and checkout | 532–629 | AT-10 API ownership, feedback, invoice, notification and persistence | Portal rendering, cookie/CSRF checks |
| Staff authorization | 1–281 | AT-09 internal API role and account lifecycle | Browser session/CSRF, append-only audit DB trigger |
| Recovery and migrations | All `verify-*.sh` plus CI inline assertions | No migration in Stage 4 | Entire legacy recovery and schema upgrade verification |

Source line ranges refer to the unmodified baseline shell script. These represent **scenario areas**, not a substitute for one-to-one assertion equivalence. Detailed parity comparison and sign-off are still required before removing any Bash assertion.

## Quality gates

1. Framework self-tests validate negative HTTP responses, safe SQL parameters and proposal payloads.
2. New system scenarios pass together, with unique synthetic per-case identities and no shared `/tmp` IDs.
3. Every new scenario is independently selectable via the existing `test_runner.py system --test` CLI and uses only an owned stack.
4. The original Maven, operational Python, isolated sandbox and entire legacy Compose/Kafka regression suites remain green.
5. The CI job runs exactly the developer system-test entrypoint and uploads sanitized JUnit and diagnostics.
6. Negative outcomes remain explicit: unauthorized HTTP results, wrong-owner reads, duplicate submissions and terminal states.

**Stage 5 extension:** [Real-browser Playwright acceptance](browser-acceptance.md) now addresses patient/staff rendered forms, login/cookie/CSRF, appointment decisions, feedback and checkout. Remaining milestones include cross-browser/accessibility validation, full assertion-parity review, restricted local recovery/migration tests, reliability/parallel-isolation and performance/security gates. Passing the demo tests is not clinical production certification.
