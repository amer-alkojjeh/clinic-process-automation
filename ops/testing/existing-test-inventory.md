# Existing automated test inventory — baseline

**Status:** Source-grounded inventory, not a coverage certification
**Inspected revision:** fix/verified-defects-2026-12-07 @ 1589780a20620d01632d7649cece17ca27f81c8c
**CI evidence:** [successful verification run #48086427596](https://github.com/amer-alkojjeh/clinic-process-automation/actions/runs/48086427596)
**Architecture:** [test-framework-architecture.md](test-framework-architecture.md)

## 1. Java — tests in existing Maven modules

### clinic-client — 5 test classes

- clinic-client/src/test/java/io/camunda/client/clinic/config/ClinicStaffAuthenticationProviderTest.java
- clinic-client/src/test/java/io/camunda/client/clinic/config/ClinicStaffRequestSigningFilterTest.java
- clinic-client/src/test/java/io/camunda/client/clinic/config/PatientAuthenticationProviderTest.java
- clinic-client/src/test/java/io/camunda/client/clinic/config/SecurityConfigTest.java
- clinic-client/src/test/java/io/camunda/client/clinic/controller/UserControllerRedirectTest.java

### clinic-server — 21 test classes

BPMN definitions and message contracts:
- clinic-server/src/test/java/io/camunda/server/clinic/BpmnCheckoutWiringTest.java
- clinic-server/src/test/java/io/camunda/server/clinic/BpmnFeedbackWorkflowTest.java
- clinic-server/src/test/java/io/camunda/server/clinic/BpmnGatewayConditionsTest.java
- clinic-server/src/test/java/io/camunda/server/clinic/BpmnLabWorkflowWiringTest.java
- clinic-server/src/test/java/io/camunda/server/clinic/BpmnWorkflowMessageContractTest.java

Security, delegates and validation:
- clinic-server/src/test/java/io/camunda/server/clinic/config/ClinicStaffAssertionFilterTest.java
- clinic-server/src/test/java/io/camunda/server/clinic/config/InternalApiAuthenticationFilterTest.java
- clinic-server/src/test/java/io/camunda/server/clinic/delegate/CheckOutTest.java
- clinic-server/src/test/java/io/camunda/server/clinic/delegate/GatewayDelegateTest.java
- clinic-server/src/test/java/io/camunda/server/clinic/delegate/LabOrderDelegatesTest.java
- clinic-server/src/test/java/io/camunda/server/clinic/validation/GlobalExceptionHandlerTest.java

Service and state behavior:
- clinic-server/src/test/java/io/camunda/server/clinic/service/ClinicAuditServiceTest.java
- clinic-server/src/test/java/io/camunda/server/clinic/service/ClinicInvoiceServiceTest.java
- clinic-server/src/test/java/io/camunda/server/clinic/service/ClinicStaffServiceTest.java
- clinic-server/src/test/java/io/camunda/server/clinic/service/DemoPricingPolicyTest.java
- clinic-server/src/test/java/io/camunda/server/clinic/service/LabOrderListenerTest.java
- clinic-server/src/test/java/io/camunda/server/clinic/service/LabOrderPublisherTest.java
- clinic-server/src/test/java/io/camunda/server/clinic/service/LabOrderServiceTest.java
- clinic-server/src/test/java/io/camunda/server/clinic/service/PasswordServiceTest.java
- clinic-server/src/test/java/io/camunda/server/clinic/service/PatientNotificationServiceTest.java
- clinic-server/src/test/java/io/camunda/server/clinic/service/ProcessServiceLifecycleTest.java

Both modules run Maven verify in separate GitHub Actions jobs. These are **test class counts**, not individual test numbers. Unit/mocked component assertions and BPMN XML wiring checks do not prove complete runtime business behavior.

## 2. Python — 4 existing unittest files

| Source | Current focus |
| --- | --- |
| scripts/test_lab_dead_letter_replay.py | Controlled dead-letter replay validation and safety behavior |
| scripts/test_lab_operations_report.py | Read-only laboratory diagnostic aggregation and thresholds |
| scripts/test_lab_alert_dispatch.py | Alert transitions, state safety, opt-in HTTPS delivery and dry-run behavior |
| scripts/test_lab_ops_check.py | One-shot aggregate report/dispatcher composition and failure propagation |

These exercise the **operational Python utilities**, mainly in isolation. They do not form a black-box patient/clinic test suite. Each is invoked via python3 -m unittest discover in the server-tests CI job.

## 3. Bash — 7 existing integration/recovery scripts

| Source | Verified script purpose | Coupling and side effects |
| --- | --- | --- |
| scripts/runtime-workflow-smoke.sh | Patient, clinic staff, appointment confirmation/alteration/rejection, feedback, invoice draft, portal notification and simulated lab workflow | 690 lines; creates data and writes IDs to /tmp/clinic-ci-* |
| scripts/verify-kafka-recovery.sh | Consumer/broker restart and duplicate-resistant lab recovery | Reads order/treatment IDs from prior smoke run; stops clinic-server and kafka |
| scripts/verify-live-kafka-recovery.sh | Consumer reconnect while clinic-server is running during broker outage | Reads IDs from prior smoke run; stops kafka |
| scripts/verify-queued-order-recovery.sh | Queued lab order persists across offline broker and unclean server shutdown | Creates its own treatment; stops kafka; SIGKILL clinic-server |
| scripts/verify-lab-error-rollback.sh | Failed synchronous laboratory start rollback | Reads IDs from prior smoke run |
| scripts/verify-kafka-crash-window.sh | Simulated lost Kafka offset acknowledgement, deterministic replay and exactly-one logical lab order/process | Reads prior IDs; SIGKILL, rewinds offsets; **CI-restricted** by explicit checks |
| scripts/verify-populated-schema-baseline.sh | Populated database Flyway baseline/migration rehearsal and row-count preservation | Stops server; pg_dump; drops flyway_schema_history; changes local .env |

**Do not run the recovery or migration scripts against a developer's persistent stack.** These must first be moved into a disposable, verified test environment with ownership guards.

## 4. CI inline integration assertions

In addition to calling these scripts, .github/workflows/verify-clinic.yml performs:
- Compose configuration, loopback-only published-port validation, build/start and PostgreSQL/Kafka readiness;
- patient login-page response and deployment of user_process, dental_clinic_process and lab_process;
- duplicate Kafka message replay with one-process/state assertion;
- malformed Kafka event quarantine to order-topic.DLT;
- safety rejection for DLT replay of an already-completed order;
- read-only laboratory operations report assertions (lag, DLT and state aggregates);
- alert dry-run state/no-network assertions and combined monitoring preview;
- service logs on failure and docker compose down --volumes --remove-orphans on completion.

The three CI jobs are server-tests, client-tests and compose-runtime. The workflow currently does **not** publish structured test artifacts through actions/upload-artifact. PR validation is configured, but no PR was open at the inspected baseline.

## 5. Dependency and migration inventory

| Execution element | Current dependency | Migration condition |
| --- | --- | --- |
| Maven tests | Java 17, Maven, module dependencies | Preserve in-place; wrap in a common local runner |
| Python utility tests | Python 3 standard library + local utility modules | Preserve in-place unless a specific defect warrants change |
| Runtime smoke | Docker Compose, .env, curl, Bash, Python assertions, PostgreSQL, Camunda REST | Split into independent fixtures and scenarios; dual-run until parity |
| CI duplicate replay | Existing order IDs in /tmp/clinic-ci-* and prior Kafka event | New independent fixture/event identity |
| Kafka recovery | Prior smoke-created order, mutable Docker broker/service state | Owned disposable Compose environment and explicit run state |
| Crash-window offset replay | CI opt-in, inactive lab group, dedicated one-broker topology | Preserve guard until replacement ownership checks are proven |
| Populated Flyway baseline | Existing populated DB, in-place .env mutation, schema-history drop | Disposable seeded migration fixture; never change developer .env |
| Browser interaction | None in tracked tests | New suite; must use an actual browser |

## 6. Audit limitations and next evidence task

This is a source-path and CI-step inventory. The first implementation milestone must expand it to a **complete assertion-level traceability matrix** (exact preconditions, assertions, test IDs, positive/negative paths, cleanup behavior and current results) before deleting or moving any existing test logic.

Current gaps confirmed from the inspected tree: no independent pytest system framework, no Playwright tests, no versioned centralized local test runner, no owned disposable local recovery sandbox, no formal requirement-to-test matrix and no CI artifact upload. These are gaps in **test architecture**, not proof of defects in the demonstrated application.
