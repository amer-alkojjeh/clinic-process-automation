# Clinic Process Automation

A Java and Spring Boot application for coordinating patient appointments, clinic decisions, feedback and simulated laboratory workflows. Camunda BPMN manages the processes, Kafka carries laboratory events, and Docker Compose runs the development environment.

![Java 17](https://img.shields.io/badge/Java-17-red?logo=openjdk&logoColor=white)
![Spring Boot 3.2.5](https://img.shields.io/badge/Spring_Boot-3.2.5-6DB33F?logo=springboot&logoColor=white)
![Camunda 7.23](https://img.shields.io/badge/Camunda-7.23-orange)
![Docker Compose](https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&logoColor=white)

## Features

| Area | Capabilities |
| --- | --- |
| Patient portal | Registration, sign-in, treatment requests, appointment history, responses to clinic decisions and notifications |
| Clinic staff portal | Role-based access, treatment review, appointment confirmation, alternative proposals and staff account administration |
| Workflow automation | Three Camunda processes connecting patient, clinic and laboratory activities through message correlation |
| Laboratory integration | Persisted orders, scheduled Kafka publishing, duplicate-event handling, dead-letter quarantine and controlled replay |
| Feedback and checkout | Patient feedback and a persisted draft checkout summary for each treatment |
| Persistence and security | PostgreSQL, Flyway migrations, patient/staff authorization and database-backed staff audit events |

## Architecture

```text
Patient browser                       Clinic staff browser
       \                                     /
        +-----------------------------------+
                         |
                   clinic-client
               Spring Boot / Thymeleaf
                         |
                   Internal REST
                         |
                   clinic-server
                Spring Boot / Camunda
                    /          \
                   v            v
              PostgreSQL       Kafka
               / Flyway      order-topic
                                  |
                           LabOrderListener
                                  |
                           lab_process
                           (Camunda)
```

The development environment contains five Docker Compose services: `clinic-client`, `clinic-server`, PostgreSQL, Kafka and ZooKeeper. Camunda runs inside `clinic-server`. The BPMN definitions are `user_process`, `dental_clinic_process` and `lab_process`.

**Technology:** Java 17, Spring Boot 3.2.5, Camunda 7.23, Thymeleaf, PostgreSQL 15, Apache Kafka 3.5, ZooKeeper 3.8, Flyway and Docker Compose. Maven, Python/pytest, Playwright and GitHub Actions provide automated verification.

For component responsibilities, authentication and event-delivery behavior, see the [development architecture](ops/development-architecture.md).

## Run locally

**Requirements:** Git and Docker Engine/Desktop with Docker Compose.

```bash
git clone https://github.com/amer-alkojjeh/clinic-process-automation.git
cd clinic-process-automation
cp .env.example .env
```

Set unique development credentials in `.env`, including PostgreSQL, Camunda, the clinic administrator, the internal API token and the staff assertion secret. Keep this file out of version control and use synthetic patient data.

```bash
docker compose up --build --detach
```

| Interface | Address |
| --- | --- |
| Patient portal | http://localhost/ |
| Clinic staff portal | http://localhost/clinic/login |

```bash
docker compose ps
docker compose logs -f clinic-client clinic-server
docker compose down
```

`docker compose down` preserves database volumes. Before starting with an existing populated database, review the [migration guidance](ops/development-architecture.md).

## Testing

The project includes Maven unit tests, Python-based integration checks, browser tests and Docker Compose recovery scenarios. The local test runner supports non-destructive verification:

```bash
python3 scripts/test_runner.py doctor
python3 scripts/test_runner.py unit --suite all
python3 scripts/test_runner.py all
```

GitHub Actions runs the [repository verification workflow](.github/workflows/verify-clinic.yml). For test isolation, supported commands and recovery-test boundaries, see the [local test runner documentation](ops/testing/local-test-runner.md).

## Documentation

- [Development architecture](ops/development-architecture.md) — components, security, persistence and laboratory event handling.
- [Testing and acceptance](ops/testing/qa07-semantic-review.md) — assertion-level verification evidence; see also the [test framework design](ops/testing/test-framework-architecture.md).
- [Laboratory operations](ops/lab-monitoring-runbook.md) — read-only diagnostics, replay precautions and alert handling.
- [Integration readiness](ops/integration-readiness.md) — review, acceptance and merge criteria.

## Scope

This repository provides a local development implementation. It does not contain deployable AWS, Kubernetes or Jenkins infrastructure. Laboratory workflows simulate completion rather than physical fulfilment; checkout records are drafts rather than issued invoices. Production clinical use, payment processing and external provider integrations require additional implementation and operational controls.
