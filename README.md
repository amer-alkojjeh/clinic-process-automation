<h1 align="center">Clinic Process Automation</h1>

<p align="center">
  <a href="https://github.com/amer-alkojjeh/clinic-process-automation/actions/workflows/verify-clinic.yml"><img alt="Development CI" src="https://img.shields.io/github/actions/workflow/status/amer-alkojjeh/clinic-process-automation/verify-clinic.yml?branch=fix%2Fverified-defects-2026-12-07&label=Development%20CI&logo=github"></a>
</p>

<p align="center">
  <a href="#core-functionality">Functionality</a> &middot;
  <a href="#system-architecture">Architecture</a> &middot;
  <a href="#getting-started">Getting started</a> &middot;
  <a href="#documentation">Documentation</a>
</p>

A Spring Boot application coordinating patient requests, clinic decisions, BPMN workflows and simulated laboratory orders.

## Technology stack

| Area | Technologies |
| --- | --- |
| Backend | <img alt="Java 17" src="https://img.shields.io/badge/Java-17-007396?style=plastic&logo=openjdk&logoColor=white"> <img alt="Spring Boot 3.2.5" src="https://img.shields.io/badge/Spring%20Boot-3.2.5-6DB33F?style=plastic&logo=springboot&logoColor=white"> <img alt="Spring Security" src="https://img.shields.io/badge/Spring%20Security-6DB33F?style=plastic&logo=springsecurity&logoColor=white"> <img alt="Spring Data JPA" src="https://img.shields.io/badge/Spring%20Data%20JPA-6DB33F?style=plastic&logo=spring&logoColor=white"> |
| User interface | <img alt="Thymeleaf" src="https://img.shields.io/badge/Thymeleaf-005F0F?style=plastic&logo=thymeleaf&logoColor=white"> <img alt="Spring MVC" src="https://img.shields.io/badge/Spring%20MVC-6DB33F?style=plastic&logo=spring&logoColor=white"> |
| Workflow | <img alt="Camunda 7.23" src="https://img.shields.io/badge/Camunda-7.23-FC5D0D?style=plastic&logo=camunda&logoColor=white"> |
| Data and messaging | <img alt="PostgreSQL 15" src="https://img.shields.io/badge/PostgreSQL-15-4169E1?style=plastic&logo=postgresql&logoColor=white"> <img alt="Flyway" src="https://img.shields.io/badge/Flyway-CC0200?style=plastic&logo=flyway&logoColor=white"> <img alt="Kafka 3.5" src="https://img.shields.io/badge/Apache%20Kafka-3.5-231F20?style=plastic&logo=apachekafka&logoColor=white"> |
| Testing and tooling | <img alt="Docker Compose" src="https://img.shields.io/badge/Docker%20Compose-2496ED?style=plastic&logo=docker&logoColor=white"> <img alt="Maven" src="https://img.shields.io/badge/Maven-C71A36?style=plastic&logo=apachemaven&logoColor=white"> <img alt="JUnit" src="https://img.shields.io/badge/JUnit-25A162?style=plastic&logo=junit5&logoColor=white"> <img alt="pytest" src="https://img.shields.io/badge/pytest-0A9EDC?style=plastic&logo=pytest&logoColor=white"> <img alt="Playwright" src="https://img.shields.io/badge/Playwright-2EAD33?style=plastic&logo=playwright&logoColor=white"> <img alt="GitHub Actions" src="https://img.shields.io/badge/GitHub%20Actions-2088FF?style=plastic&logo=githubactions&logoColor=white"> |

## Core functionality

| Area | Capabilities |
| --- | --- |
| Patient portal | Registration, treatment requests, decisions, notifications and feedback |
| Clinic staff portal | Role-based access, treatment review, scheduling and account management |
| Workflow automation | Correlated patient, clinic and simulated laboratory BPMN processes |
| Laboratory integration | Durable orders, Kafka publishing and consumption, deduplication and guarded dead-letter replay |
| Checkout | Persisted provisional treatment summaries (not issued invoices) |

## System architecture

```text
Patient browser --> Patient portal --+
                                     +--> REST API --> Camunda --> Lab integration
Staff browser   --> Staff portal ----+

REST API -----------------------------> PostgreSQL
Camunda ------------------------------> PostgreSQL
Lab integration <---------------------> PostgreSQL
Lab integration <---------------------> Kafka
```

Patient and staff portals run in `clinic-client`; the REST API, Camunda and laboratory publisher/listener run in `clinic-server`. See [development architecture](ops/development-architecture.md) for implementation boundaries.

## Getting started

For the local development demonstration, install Git and Docker with Compose support.

```bash
git clone https://github.com/amer-alkojjeh/clinic-process-automation.git
cd clinic-process-automation
cp .env.example .env
# Set unique development credentials in .env before startup.
docker compose up --build -d
```

Patient portal: <http://localhost/> &middot; Staff portal: <http://localhost/clinic/login>

Stop with `docker compose down` (database volumes are preserved). Use synthetic patient data; never commit `.env`.

## Testing

```bash
python3 scripts/test_runner.py doctor
python3 scripts/test_runner.py unit --suite all
python3 scripts/test_runner.py all
```

GitHub Actions runs [repository verification](.github/workflows/verify-clinic.yml). For isolation, browser scenarios and recovery-test boundaries, see the [local test runner](ops/testing/local-test-runner.md). CI success does not establish clinical-production readiness.

## Documentation

| Engineering | Verification and operations |
| --- | --- |
| [Development architecture](ops/development-architecture.md) | [Local test runner](ops/testing/local-test-runner.md) |
| [Test framework design](ops/testing/test-framework-architecture.md) | [QA-07 semantic review](ops/testing/qa07-semantic-review.md) |
| [Integration readiness](ops/integration-readiness.md) | [Laboratory monitoring](ops/lab-monitoring-runbook.md) |

## Scope

This repository is a development demonstration, not a deployed clinical-production system. Laboratory completion is simulated, checkout records are drafts, and real laboratory provider, payment and production infrastructure integrations remain outside its implemented scope.
