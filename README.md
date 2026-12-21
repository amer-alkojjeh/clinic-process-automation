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
| Backend | <img alt="Java 17" src="https://img.shields.io/badge/Java-17-24292F?style=flat&labelColor=24292F&logo=openjdk&logoColor=FFFFFF"> <img alt="Spring Boot 3.2.5" src="https://img.shields.io/badge/Spring%20Boot-3.2.5-24292F?style=flat&labelColor=24292F&logo=springboot&logoColor=6DB33F"> <img alt="Spring Security" src="https://img.shields.io/badge/Spring%20Security-24292F?style=flat&labelColor=24292F&logo=springsecurity&logoColor=6DB33F"> <img alt="Spring Data JPA" src="https://img.shields.io/badge/Spring%20Data%20JPA-24292F?style=flat&labelColor=24292F&logo=spring&logoColor=6DB33F"> |
| User interface | <img alt="Thymeleaf" src="https://img.shields.io/badge/Thymeleaf-24292F?style=flat&labelColor=24292F&logo=thymeleaf&logoColor=58B969"> <img alt="Spring MVC" src="https://img.shields.io/badge/Spring%20MVC-24292F?style=flat&labelColor=24292F&logo=spring&logoColor=6DB33F"> |
| Workflow | <img alt="Camunda 7.23" src="https://img.shields.io/badge/Camunda-7.23-24292F?style=flat&labelColor=24292F&logo=camunda&logoColor=FC5D0D"> |
| Data and messaging | <img alt="PostgreSQL 15" src="https://img.shields.io/badge/PostgreSQL-15-24292F?style=flat&labelColor=24292F&logo=postgresql&logoColor=4169E1"> <img alt="Flyway" src="https://img.shields.io/badge/Flyway-24292F?style=flat&labelColor=24292F&logo=flyway&logoColor=FF5C57"> <img alt="Apache Kafka 3.5" src="https://img.shields.io/badge/Apache%20Kafka-3.5-24292F?style=flat&labelColor=24292F&logo=apachekafka&logoColor=FFFFFF"> |
| Testing and tooling | <img alt="Docker Compose" src="https://img.shields.io/badge/Docker%20Compose-24292F?style=flat&labelColor=24292F&logo=docker&logoColor=2496ED"> <img alt="Maven" src="https://img.shields.io/badge/Maven-24292F?style=flat&labelColor=24292F&logo=apachemaven&logoColor=E64B5D"> <img alt="JUnit" src="https://img.shields.io/badge/JUnit-24292F?style=flat&labelColor=24292F&logo=junit5&logoColor=25A162"> <img alt="pytest" src="https://img.shields.io/badge/pytest-24292F?style=flat&labelColor=24292F&logo=pytest&logoColor=0A9EDC"> <img alt="Playwright" src="https://img.shields.io/badge/Playwright-24292F?style=flat&labelColor=24292F&logo=playwright&logoColor=2EAD33"> <img alt="GitHub Actions" src="https://img.shields.io/badge/GitHub%20Actions-24292F?style=flat&labelColor=24292F&logo=githubactions&logoColor=2088FF"> |

## Core functionality

| Area | Capabilities |
| --- | --- |
| Patient portal | Registration, treatment requests, decisions, notifications and feedback |
| Clinic staff portal | Role-based access, treatment review, scheduling and account management |
| Workflow automation | Correlated patient, clinic and simulated laboratory BPMN processes |
| Laboratory integration | Durable orders, Kafka publishing and consumption, deduplication and guarded dead-letter replay |
| Checkout | Persisted provisional treatment summaries (not issued invoices) |

## System architecture

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/clinic-process-architecture-dark.png">
  <source media="(prefers-color-scheme: light)" srcset="docs/assets/clinic-process-architecture-light.png">
  <img src="docs/assets/clinic-process-architecture-light.png" alt="Clinic Process Automation system architecture" width="700">
</picture>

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
