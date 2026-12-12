# Clinic Process Automation

A Spring Boot application that coordinates patient treatment requests, clinic decisions, and laboratory orders through Camunda BPMN workflows.

The repository currently provides a Docker Compose development environment. The cloud deployment technologies mentioned in earlier project descriptions are not implemented as deployable infrastructure in this repository.

## Current implementation

| Area | Implementation |
|---|---|
| Patient application | Registration, login, treatment request, treatment history and status restoration after re-login |
| Clinic staff application | Staff sign-in, treatment queue, request review, confirmation, and alternative appointment proposal |
| Workflow engine | Camunda 7.23 with three executable BPMN processes |
| Patient–clinic integration | Message-based correlation between patient and clinic process instances |
| Persistence | PostgreSQL; Flyway-managed application tables; separate Camunda schema updates |
| Laboratory integration | Kafka order event starts the laboratory BPMN process |
| Patient feedback | Rating and optional comments are persisted; the patient feedback task is completed |
| Local orchestration | Docker Compose |
| Automated verification | GitHub Actions: Maven tests and Dockerized runtime scenarios |

## Architecture

~~~text
Patient browser                         Clinic staff browser
      |                                         |
      +------------------+----------------------+
                         |
                         v
              clinic-client
          Spring Boot / Thymeleaf
                         |
                  Internal REST
                         |
                         v
              clinic-server
          Spring Boot / Camunda 7
                 /           \\
                v             v
           PostgreSQL       Kafka
                               |
                         order-topic
                               |
                               v
                       LabOrderListener
                               |
                               v
                         lab_process
~~~

The application is split into two Spring Boot services:

- clinic-client serves the patient and clinic staff web interfaces.
- clinic-server exposes the internal REST API, persists application data, and hosts the Camunda process engine and Kafka integration.

The backend port is intended for internal service communication. The local Compose configuration binds the patient/staff web application on `127.0.0.1:80`. Development-only PostgreSQL, Camunda backend, Kafka, and ZooKeeper port mappings are also bound exclusively to `127.0.0.1`, preventing accidental LAN exposure. Requests to the clinic-server `/client/**` REST endpoints additionally require the `X-Clinic-Internal-Token` header, configured from `CLINIC_INTERNAL_TOKEN` and sent only by the clinic-client server component. This internal service credential does not replace end-user authentication or role authorization. Clinic staff actions additionally require a short-lived HMAC-SHA256 assertion of their staff ID, request method, path, and timestamp. The clinic-client signs this assertion using an independent `CLINIC_STAFF_ASSERTION_SECRET`; the backend checks the signature and then reloads the staff account and current role from PostgreSQL. Bare staff ID headers are rejected. The signing secret must be shared between the two backend services, kept separate from the internal API token, replaced for each deployment, and stored outside source control. Signed assertions are valid for at most two minutes with a 30-second future-skew allowance; this is not a replay-proof authentication scheme or a replacement for HTTPS, browser authentication, or production secret rotation.

## BPMN workflows

### Patient workflow — user_process

1. Patient logs in and submits a treatment request.
2. The patient treatment-request task is completed.
3. The clinic process starts using the ClinicTreatmentRequest message.
4. The patient process waits for the clinic decision.
5. The patient receives either a confirmation or a proposed alternative.
6. The patient accepts or declines.
7. The decision is correlated back to the clinic process.
8. On acceptance, the patient process continues toward the appointment timer and subsequent workflow activities.
9. After the clinic requests feedback and the patient workflow reaches its feedback task, the patient submits a rating and optional comments.
10. Feedback is persisted in PostgreSQL and the patient feedback task is completed.

### Clinic workflow — dental_clinic_process

1. A treatment request starts the clinic process.
2. Clinic staff review the request.
3. Staff either proceed with the requested appointment or propose an alternative.
4. The clinic decision is correlated to the patient process through ClinicDecision.
5. The clinic process waits for the patient's response through PatientDecision.
6. The process continues after acceptance or ends after rejection.

### Laboratory workflow — lab_process

An order event on Kafka topic order-topic is consumed by LabOrderListener. The listener starts the laboratory process using the LabProcessStartMessage message.

Special-treatment lab requests now create a durable `lab_orders` record with a stable order ID, treatment ID, and the original treatment-type description. No SKU or product catalogue is invented: `product_id` remains null. A scheduled publisher sends committed requests to Kafka with at-least-once semantics; the laboratory consumer validates the persisted request and deduplicates replayed events before triggering `lab_process`. The BPMN completion delegate records `LAB_WORKFLOW_COMPLETED`, **not** physical manufacturing, shipping, or delivery. Creating a laboratory order now keeps `cancelled=false`, allowing the confirmed clinic process to reach its normal checkout/feedback path rather than erroneously requesting a second clinic review for a treatment that remains `CONFIRMED`. This is a demonstration-only routing correction, not proof of product fulfilment. Any real-world follow-up appointments require a separately defined business workflow. Product specification, vendor integration, delivery tracking, and production-grade messaging remain future work; dead-letter quarantine and manually controlled replay are implemented in the development environment.

## Run locally

Requirements:

- Docker Desktop with Docker Compose
- Git

Clone the repository and prepare the environment:

~~~bash
git clone https://github.com/amer-alkojjeh/clinic-process-automation.git
cd clinic-process-automation
cp .env.example .env
~~~

Edit .env before starting the services. In particular, change the local database, Camunda, bootstrap clinic administrator, and CLINIC_INTERNAL_TOKEN credentials. The bootstrap username/password are used only to create the first administrator; subsequent staff accounts are managed in the clinic administration interface. Keep `SESSION_COOKIE_SECURE=false` for local HTTP; set it to `true` when serving the application exclusively over HTTPS.

Database schema management:
- Application tables (`users`, `treatment`, `clinic_staff_accounts`, `patient_feedback`, and the audit log) are owned by versioned Flyway migrations. Hibernate validates mappings instead of modifying tables.
- Camunda 7 manages its separate workflow-engine tables through its own schema updater, even though the same PostgreSQL database is used.
- **Existing persistent databases:** stop the application, back up PostgreSQL, inspect the existing schema, then set `CLINIC_FLYWAY_BASELINE_ON_MIGRATE=true` for exactly the first migration startup. Flyway will baseline an existing nonempty schema at version 0 and apply migrations. Restore this setting to `false` once the schema history table exists. Application-table migrations use `CREATE TABLE IF NOT EXISTS` to preserve existing tables; mismatched column types fail at Hibernate validation rather than being silently rewritten.
- Never use `docker compose down --volumes` on a database containing records you intend to retain.

Start the application:

~~~bash
docker compose up --build --detach
~~~

Open the applications:

| Application | URL |
|---|---|
| Patient interface | http://localhost/ |
| Clinic staff sign-in | http://localhost/clinic/login |

The initial clinic administrator is bootstrapped from these environment variables:

~~~dotenv
CLINIC_STAFF_USERNAME=clinic
CLINIC_STAFF_PASSWORD=change-me-local-only
~~~

These are development defaults, not production credentials. Replace them in .env.

Useful commands:

~~~bash
# Follow application logs
docker compose logs -f clinic-client clinic-server

# Show container status
docker compose ps

# Stop the application and retain database volumes
docker compose down

# Stop the application and delete database volumes
docker compose down --volumes
~~~

## Test-framework architecture (proposed)

The current Java, Python unittest, Bash integration and GitHub Actions checks are described in [the source-grounded test inventory](ops/testing/existing-test-inventory.md). A locally reproducible, independently debuggable test architecture is specified in [Test framework architecture — RFC 1](ops/testing/test-framework-architecture.md), with [testing boundaries](ops/testing/adr-0001-testing-boundaries.md) and [disposable environment safety](ops/testing/adr-0002-disposable-test-environments.md) as proposed architecture decisions. Stage 1 adds a [dedicated disposable local test stack](ops/testing/disposable-local-test-stack.md), whose resources are verified before cleanup. Stage 2 adds the [unified local test runner](ops/testing/local-test-runner.md) for existing Java/Python unit suites and isolated HTTP/BPMN readiness checks. Stage 3 introduces [two independent pytest system pilots](ops/testing/system-test-pilots.md) for clinic appointment confirmation and simulated Kafka laboratory completion. Stage 4 expands independent [functional system coverage](ops/testing/system-functional-expansion.md) to alternative decisions, staff roles, notifications, feedback and checkout. Stage 5 adds optional [real-browser Playwright acceptance](ops/testing/browser-acceptance.md) for patient and staff portal forms, sessions, CSRF, appointment decisions, feedback and checkout. Complete Bash assertion parity, Firefox/WebKit coverage, accessibility audits and **locally enabled destructive recovery tests** remain unfinished.

## Automated verification

The workflow .github/workflows/verify-clinic.yml runs:

1. mvn verify for clinic-server.
2. mvn verify for clinic-client.
3. Docker Compose configuration validation and stack startup.
4. PostgreSQL, Kafka, application, and BPMN deployment checks.
5. Patient registration and Spring Security login, including password hashing, safe principal data, and treatment history restoration after re-login.
6. Patient/clinic role isolation, CSRF rejection, session cookie attributes, and patient and clinic logout invalidation.
7. Bootstrap administrator creation, staff account creation, admin-only account management, disabled-account login rejection, and staff account re-enablement.
6. Patient ownership checks for treatment reads and responses.
7. End-to-end clinic confirmation and patient acceptance.
8. End-to-end alternative appointment proposal and patient acceptance.
9. End-to-end alternative appointment proposal and patient rejection.
10. Kafka-to-laboratory process initiation and completion.
11. Patient feedback availability, ownership checks, persistence, duplicate rejection, and process completion.

The runtime workflow uses synthetic patient data.

## Important implementation boundaries

The following parts still require implementation or a separate production design:

- The client uses separate Spring Security authentication flows for patients and clinic staff. Patient credentials are validated by the patient password service; clinic staff credentials are checked against BCrypt hashes in PostgreSQL. The environment-configured bootstrap account is created once as `ROLE_CLINIC_ADMIN`; the administrator can create and enable/disable individual `ROLE_CLINIC_STAFF` accounts. The admin role also inherits clinic staff access. CSRF protection, session-ID rotation, logout, separate patient/clinic route authorization, and active-session invalidation when a staff account is disabled are enabled. SSO and MFA remain unimplemented.
- Internal clinic REST requests require a shared service token in addition to the Compose network boundary. Development port mappings are loopback-only. Production deployment still requires individual staff identity management, MFA, fine-grained authorization, credential rotation, audit logging, and privacy controls.
- Durable patient portal notifications now cover clinic decisions and feedback availability. Notifications are idempotent by treatment and kind, are visible only to the patient through the authenticated client, and support read/unread tracking. The optional email queue is not active: SMTP delivery and provider integrations remain explicitly unimplemented; no patient emails are sent.
- Feedback notification currently makes feedback available in the patient portal; it does not send an external email.
- Checkout now persists **one provisional draft per treatment** when the BPMN checkout task executes. It snapshots a configurable demonstration unit price and discount, with `BigDecimal` monetary calculations (default: 30.00 USD less 10%, total 27.00 USD, preserving the original $30/10% example). There is no service-specific price list, tax calculation, invoice issuing, payment integration, or settlement; drafts are explicitly **not tax invoices** and never imply payment. Drafts are readable from the patient history after treatment completion; another patient's draft cannot be retrieved by that patient's identifier. Changing demo defaults does not rewrite saved drafts.
- Lab orders have durable state and Kafka replay protection, but there is no approved product catalogue, SKU selection, physical manufacture, shipment confirmation or delivery tracking. A completed lab BPMN run is explicitly not proof of product fulfilment.
- The repository does not currently contain Kubernetes manifests, Helm charts, Terraform infrastructure, or a Jenkins pipeline. A production cloud deployment remains a separate milestone.
- Before handling real patient data, complete production hardening: SSO/MFA, managed secret rotation, audit logging, data-retention controls, HTTPS deployment, and a deployment-specific privacy/security review.

## Technology

- Java 17
- Spring Boot 3.2.5
- Camunda BPM 7.23
- PostgreSQL 15
- Apache Kafka 3.5
- ZooKeeper 3.8
- Docker Compose
- Thymeleaf

### Demonstration checkout configuration

`CLINIC_DEMO_BASE_PRICE` (default `30.00`), `CLINIC_DEMO_DISCOUNT_RATE` (default `0.10`), and `CLINIC_DEMO_CURRENCY` (default `USD`) control the **simulation only**. USD is an explicit demo interpretation of the original `$` label, not a confirmed business currency. Invoices remain `DRAFT`: they are provisional checkout summaries with no tax, legal issuance, payment, refund, or collection behavior. Define the actual clinic's services, currencies, tax treatment, and price approvals before adding issued invoices or payments.

### Staff identity assertions and audit integrity

The authenticated clinic-client service signs staff action requests with HMAC-SHA256 using `CLINIC_STAFF_ASSERTION_SECRET`, distinct from `CLINIC_INTERNAL_TOKEN`. Signatures bind staff ID, Unix timestamp (seconds), HTTP method, and absolute request path; they expire after 120 seconds (with 30 seconds accepted clock skew). Plain `X-Clinic-Staff-Id` requests are rejected even with a valid internal token, including for clinic queue and treatment-detail reads. The backend revalidates the staff member's enabled state and role against PostgreSQL. Rotate both credentials and use a managed secrets mechanism outside local development.

Migration V6 adds a PostgreSQL trigger preventing ordinary `UPDATE` and `DELETE` operations against existing `clinic_audit_events`. This is a defence against accidental or normal application-level mutation, **not immutable external storage**: the development database owner or a privileged administrator can disable triggers. A production audit system still needs restricted DB privileges, off-host export, access monitoring, retention rules, and a tamper-evident store. The signed staff assertion is scoped to the current request method/path but can be replayed within its validity window if captured; HTTPS and independent service credentials are required.

### Terminal treatment state integrity

The direct `ProcessService.cancelAppointment` and `completeAppointment` operations now reject invalid terminal-state changes. A completed or already-canceled treatment cannot be canceled again, and only a confirmed treatment can be marked complete through the direct completion operation. Both operations are transactional so that persistence and active Camunda instance deletion participate in a single service boundary. These internal lifecycle operations are not exposed as new public API endpoints; patient response rejection remains handled by its existing BPMN flow.

### Laboratory Kafka failure policy

The order producer explicitly requires all broker acknowledgements and enables Kafka producer idempotence. For a new laboratory consumer group with no committed Kafka offset, the consumer starts at the **earliest retained offset** so that an order published during a cold-start or broker restart is not silently skipped. Existing committed offsets remain authoritative. Durable order IDs and idempotent workflow checks remain necessary because replay can occur.

Previously committed `QUEUED` orders are retried by the scheduled publisher after failed sends; an interrupted publisher retains its thread interrupt status and leaves the durable order pending. This does not eliminate duplicates across producer restarts, so the existing persisted order ID and consumer state checks remain mandatory.

The laboratory consumer now uses a bounded error policy: three retries at one-second intervals for retryable failures, then sends the original record to `order-topic.DLT`. Invalid payloads and other `IllegalArgumentException` failures bypass retries and go directly to that topic. Provision `order-topic.DLT` with at least as many partitions as `order-topic` and monitor it operationally. Dead-letter records require manual inspection and an explicitly controlled replay procedure; automatic reconciliation and production monitoring are not implemented. The CI Docker scenario provisions the topic and verifies that a malformed event is quarantined.

### Kafka broker/consumer restart rehearsal

The Docker CI workflow now stops the clinic server and the single Kafka broker, starts Kafka again, checks persistence of dead-letter offsets, restarts the server, and publishes both a duplicate completed laboratory order and a new malformed record. The test requires the restarted consumer to quarantine that new invalid record, preserve one lab workflow for the order, and keep the order in `LAB_WORKFLOW_COMPLETED`. This demonstrates recovery from a clean restart in the development stack; it does not simulate abrupt power loss, cross-host replication, prolonged broker outage, or production disaster recovery.

### Live Kafka broker outage rehearsal

A separate CI scenario stops only the Kafka broker while the clinic server remains running. It verifies the application's Camunda REST endpoint and previously completed lab order remain available, restarts Kafka without restarting the server, and checks that the original consumer processes a new invalid record into the dead-letter topic. Replaying a completed laboratory event must not create another lab process. This tests live reconnection in a single-broker development deployment, not availability guarantees for a production Kafka cluster or pending orders created while disconnected.

### Queued lab order recovery during an outage

CI confirms a new special-treatment appointment through the real patient and clinic APIs, stops Kafka before the appointment timer, and verifies its laboratory order remains QUEUED in PostgreSQL. With Kafka still offline, the test forcibly kills the clinic server (SIGKILL) and verifies the committed QUEUED order survives. It then restarts Kafka and the clinic server, and verifies a single simulated laboratory process completes the order. This exercises persistence across an unclean publisher shutdown before successful Kafka delivery, using only synthetic data. It does not imply product delivery, Kafka/PostgreSQL atomicity, or durability following actual host power loss.

### Operator-controlled laboratory dead-letter replay

The single-broker development stack includes scripts/replay-lab-dead-letter.py. Default behavior is a validation-only dry run: select an exact order-topic.DLT partition and offset, and supply a human-reviewed replacement JSON event containing exactly orderId, treatmentId and treatmentType. The tool reads the source, checks matching identity when possible, and verifies the event against the persisted lab_orders row. Only QUEUED or PUBLISHED orders are replayable. PROCESSING and LAB_WORKFLOW_COMPLETED orders are rejected to prevent uncertain or duplicate fulfillment.

Export POSTGRES_USER and POSTGRES_DB from .env, then create a corrected event JSON file and run:

    python3 scripts/replay-lab-dead-letter.py --event /tmp/corrected-event.json --source-partition 0 --source-offset 0

If the original DLT record is unparseable or lacks correlation fields, use --accept-unparseable-source only after independently reviewing that association. A successful dry run is not permission to publish. Actual publication requires all of --publish, --confirm-reviewed and --audit-log /path/outside/repo/lab-replays.jsonl. The log records source location, hashes, order ID, and submission result without storing the event body. This local JSONL file is not a tamper-proof compliance audit; production replay requires approval policy, access controls, secure retention and monitoring. The script never automatically republishes poison messages and does not reconcile PROCESSING orders or prove final consumer completion.

### Lab process error rollback verification

The Docker integration suite also attempts a direct Camunda message start for an order that is already LAB_WORKFLOW_COMPLETED. The synchronous lab completion delegate must reject the operation. The test verifies an error response, no second persisted lab process for that order, and unchanged database status. This covers a delegate-thrown application exception; it does not simulate a crash between database commit and message acknowledgement or prove disaster-recovery behavior.

### Simulated post-commit/pre-offset-ack crash recovery

The CI Docker suite now SIGKILLs clinic-server after its lab order has completed, while preserving PostgreSQL and Kafka. With the consumer inactive, it explicitly rewinds the disposable Kafka consumer group lab to an earlier offset (as if an acknowledgement had been lost), restarts the server, and waits for Kafka message replay. The test checks consumer catch-up, renewed dead-letter quarantine, exactly one historical laboratory process for the original order, and unchanged completed order state.

This script resets offsets and MUST ONLY run in the disposable single-broker CI environment, NEVER in production. It refuses to run unless GitHub Actions is detected and the CI step explicitly sets CLINIC_ALLOW_OFFSET_RESET_IN_CI=1. It deterministically reproduces the replay consequence of a crash after a database commit but before the Kafka offset acknowledgement; SIGKILL itself is not synchronized to the commit boundary. It does not establish atomic transactions across Kafka and PostgreSQL, actual power-loss durability, or multi-broker failover.

### Read-only laboratory operational snapshot

Export POSTGRES_USER and POSTGRES_DB from .env, then run:

    python3 scripts/lab-operations-report.py

The JSON snapshot exposes only aggregate laboratory counts for QUEUED, PUBLISHED, PROCESSING and LAB_WORKFLOW_COMPLETED, the maximum elapsed time in each unfinished status, the Kafka group lab consumer lag, and the sum of order-topic.DLT partition end offsets. It does not expose patient identities, order IDs or message payloads. PUBLISHED and PROCESSING age measurements use published_at (falling back to created_at); there is no separate processing_started_at field, so the latter is an approximation.

Use --queued-age, --published-age, --processing-age and --max-lag to configure warning thresholds; --fail-on-warning returns exit code 2 for automation, while still printing JSON. Database failures return exit code 1. Kafka inspection failures are shown as explicit unavailable-metric warnings rather than fabricated zeros. A nonzero dead-letter end offset is historical activity, NOT a measure of unresolved quarantine records; operational remediation requires reviewing the source events and the replay log. This is a read-only diagnostic snapshot, not a metrics server, alert-delivery integration or production observability platform.

### Optional laboratory alert dispatch (manual/scheduler-integrated)

The read-only operational report can be evaluated by scripts/lab-alert-dispatch.py. It compares current warning codes against the previously delivered state, generates an event only when a warning appears or clears, and detects increases in the cumulative Kafka DLT end offset. A first observation establishes a historical DLT baseline without presenting old records as new incidents. DLT growth can also include re-quarantined records following Kafka replay, so this is not a unique-case count. A falling offset produces an explicit counter-reset event.

All outputs contain aggregate event codes, severity, transitions and counts only; patient identifiers and event bodies are excluded. Stale input (more than ten minutes old by default), invalid warning identifiers, corrupt state or a snapshot older than the stored state cause the command to fail. If Kafka is temporarily unavailable, the last known DLT offset is retained for comparison after recovery.

By default, the following preview neither sends notifications nor writes state:

    python3 scripts/lab-operations-report.py > /tmp/clinic-lab-snapshot.json
    python3 scripts/lab-alert-dispatch.py --snapshot /tmp/clinic-lab-snapshot.json --state-file /var/lib/clinic-ops/lab-alert-state.json

For a configured HTTPS JSON webhook, operators can explicitly set CLINIC_LAB_ALERT_WEBHOOK_URL and optionally CLINIC_LAB_ALERT_WEBHOOK_TOKEN through their secret manager, then add --send to the second command. The target must accept a generic JSON POST with source, observed_at_utc, and events fields. Redirection is rejected; authorization tokens are never printed. State is atomically updated after successful delivery (or when there are no new events), with an exclusive local lock and file permissions of 0600. A delivery failure leaves the prior state unchanged for retry. A crash after delivery but before state persistence can send a duplicate notification; webhook consumers should deduplicate when required.

Run the paired commands through an operator-managed scheduler with a persistent state directory; do not rely on ephemeral CI containers or the clinic HTTP API for operational alerts. CI tests the default offline preview, transition semantics, storage safeguards, and mocked deliveries; it does not send actual notifications. This is a lightweight optional integration point, not a fully configured production monitoring or incident-response platform.

### Single-command laboratory operations check

Use python3 scripts/lab-ops-check.py --state-file /path/outside/repository/alerts.json
after exporting the Compose database credentials. It runs the existing aggregate
report and alert preview with a private temporary snapshot and produces combined
JSON. It is read-only and does not contact any webhook unless --send is supplied.
With --send and a configured HTTPS webhook, it persists alert state only after
successful notification delivery or a clean no-event check. The script does not
install or activate background scheduling.

See ops/lab-monitoring-runbook.md for setup, optional scheduling, alert thresholds,
incident-response guidance and secret-handling requirements.

### Integration readiness and branch acceptance

The GitHub Actions verification workflow now runs for development-branch pushes, pull requests targeting `main`, and pushes to `main` after integration. The workflow can also be requested manually once available from the default branch. Obsolete runs for the same branch or PR are canceled to keep CI results current. No automatic pull request, merge, or deployment is configured.

See `ops/integration-readiness.md` for a human-controlled review and squash-merge checklist, including exact-commit CI verification, commit attribution review, and the distinction between a passing demonstration build and clinical production readiness.
