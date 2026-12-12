# Development architecture and implementation boundaries

This document contains implementation details intentionally kept out of the repository's main `README.md`. It describes the Docker Compose **development demonstration**, not an approved production or clinical deployment.

## Application and workflow boundaries

- `clinic-client` serves patient and staff routes using Spring Boot, Spring Security and Thymeleaf. It forwards internal requests to `clinic-server`.
- `clinic-server` hosts the application API, Camunda 7 process engine, data-access layer, scheduled laboratory publisher and Kafka listener.
- `user_process`, `dental_clinic_process` and `lab_process` are the three executable process keys.
- PostgreSQL stores application entities and Camunda engine state. Application migrations use Flyway; Camunda maintains its own engine tables.
- The development broker uses Kafka and ZooKeeper in one Docker Compose environment. This is not a multi-broker production topology.

Patient acceptance advances correlated workflow instances. A special treatment produces a persistent laboratory order; a routine consultation does not create one. Simulated laboratory completion advances workflow state without representing manufacture, shipment or external vendor fulfillment.

## Authentication, authorization and audit

The patient and clinic staff interfaces have separate Spring Security authentication flows. Staff accounts include `ROLE_CLINIC_ADMIN` and `ROLE_CLINIC_STAFF`; disabled accounts cannot authenticate. Session handling, route-role restrictions, CSRF defenses, and patient data ownership checks are implemented for the demo.

The `clinic-client` service sends `X-Clinic-Internal-Token` for internal `/client/**` requests. Clinic staff actions also carry an HMAC-SHA256 assertion of staff identity, request method, absolute path and timestamp, signed with `CLINIC_STAFF_ASSERTION_SECRET`. The backend reloads the staff account and role from PostgreSQL; an unsigned staff ID header is insufficient. Assertions have a short validity window and are not replay-proof. Production operation requires HTTPS, managed credential rotation and a deployment security review.

Staff actions create attributed audit events. Flyway migration V6 adds a trigger that rejects ordinary `UPDATE` and `DELETE` on `clinic_audit_events`. A privileged database owner can bypass or disable it; this is **not** immutable off-host audit storage.

## Persistence and migration

Application tables are maintained by versioned Flyway migrations; Hibernate validates rather than automatically changing application schemas. An existing database must be backed up and examined before migration. For the first startup of an existing populated schema, `CLINIC_FLYWAY_BASELINE_ON_MIGRATE=true` can enable a one-time version-0 baseline; return it to `false` after the schema history table has been initialized. Fresh databases leave the setting disabled.

Preserve persistent data by using `docker compose down` without `--volumes`. Never run destructive migration, consumer-offset reset or test-environment cleanup against a shared or production database or broker.

## Laboratory order delivery and failure handling

A confirmed special-treatment request creates a durable `lab_orders` record with a stable order ID and `QUEUED` state. The scheduled publisher retries committed queued records after failed sends and uses Kafka producer acknowledgements and idempotence. Delivery is at least once; a crash may produce duplicates.

The laboratory consumer validates persisted order identity and treatment metadata before correlating `LabProcessStartMessage` to Camunda. Completed order IDs are deduplicated to avoid starting a second simulated workflow. In `application.yaml`, a **new consumer group without committed offsets** starts at the earliest retained record; an existing committed offset remains authoritative.

Invalid or repeatedly failing Kafka messages are quarantined in `order-topic.DLT`. Operators must inspect and manually authorize any replay. The default `scripts/replay-lab-dead-letter.py` mode only validates an event; actual publishing requires explicit confirmation and an external audit log. Replaying a `PROCESSING` or `LAB_WORKFLOW_COMPLETED` order is rejected.

The development CI includes broker outage, unclean server shutdown, replay and migration rehearsals. These are bounded synthetic simulations; they do not prove power-loss safety, Kafka/PostgreSQL atomicity, exactly-once transport or multi-host disaster recovery. Consult the [QA-07 semantic review](testing/qa07-semantic-review.md) for the latest evidence and unresolved comparisons.

## Patient notifications, feedback and checkout

Clinic decision and feedback-availability notifications are persisted in the patient portal with owner-only access and read/unread state. They are **not SMTP emails**; an external mail provider is not configured.

Patient feedback is persisted and linked to the workflow. Checkout creates a provisional, demo-only draft per treatment using configurable example price, discount and currency. Drafts are not tax invoices and do not indicate payment or settlement. Price lists, legal invoicing, refunds and payment provider integration are outside the current implementation.

## Operational tools and implementation status

Read-only laboratory scripts report aggregate order counts, consumer lag and dead-letter offsets. Alert evaluation is a dry-run by default; optional webhook delivery must be separately configured and explicitly enabled, with operator-managed state and scheduling. See the [laboratory monitoring runbook](lab-monitoring-runbook.md) for approved usage and privacy precautions.

The independent Python test framework uses owned disposable Compose projects, JUnit/pytest and optional Chromium browser scenarios. The seven original Bash regressions and protected CI workflow remain authoritative until per-assertion semantic review is signed off. See the [local test runner](testing/local-test-runner.md) and [legacy parity documentation](testing/legacy-assertion-parity.md).

**Deployment boundary:** AWS, Kubernetes, EKS, Jenkins, external laboratory providers, production alerting and real payment processing are not deployed from this repository. An internet-facing clinical service requires a separately approved architecture, security and privacy assessment, and operations plan.
