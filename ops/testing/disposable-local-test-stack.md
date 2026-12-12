# Disposable local test stack — Stage 1

**Implementation scope:** Test environment and safety harness only. This is not yet a full local pytest or browser test runner.
**Branch:** fix/verified-defects-2026-12-07
**Requires:** Docker Engine/Docker Desktop and Docker Compose **2.24.4+**, Python 3, Git. On Windows use WSL2 + Docker Desktop with WSL integration.

The existing `docker-compose.yml` and `docker-compose.override.yml` remain the developer environment. This tool runs the same base Compose services with a **separate test override** and a unique project, generated credentials and Docker resources.

## Commands (from repository root)

~~~bash
python3 scripts/test_env.py doctor
python3 -m unittest discover -s tests/framework_tests -p 'test_*.py'

# The only non-destructive allocation operation.
run_id=$(python3 scripts/test_env.py create)
echo "Test run: $run_id"

# Build/start a disposable copy of the complete app.
python3 scripts/test_env.py start "$run_id"
python3 scripts/test_env.py status "$run_id"

# Test endpoints are printed by 'start'; their host ports are dynamic.
# Stop ONLY the run you created (this deletes its test PostgreSQL volume).
python3 scripts/test_env.py stop "$run_id"
~~~

**Do not run `docker compose down --volumes` without identifying the project.** The stop command verifies Docker daemon identity and ownership labels before deleting the test-only resources. If it refuses, investigate the mismatch rather than bypassing safety checks. If startup fails, the allocation remains on disk so the operator can diagnose and invoke `stop RUN_ID` for validated cleanup.

The local harness generates private files under ignored `.clinic-test-runs/<run_id>/`, including `test.env` and `manifest.json`. These paths contain generated development credentials; do not commit them. The normal repository `.env` is never read, modified or deleted by the controller. If environment setup is interrupted, the run ID identifies the remaining sandbox.

## What makes the sandbox distinct

- Compose runs explicitly with `-f docker-compose.yml -f tests/infra/compose.test.yml`, excluding the normal implicit development override.
- All five containers have unique run-specific names and ownership labels; the named PostgreSQL volume and project network have matching labels.
- Clinic client and server are published only on **dynamic 127.0.0.1 ports**; Kafka, ZooKeeper and PostgreSQL are not published to the host.
- The runner strips inherited application/Compose environment variables from subprocesses and generates distinct credentials for the five private authentication secrets.
- The run manifest binds the project name and random owner token to the actual Docker **context and engine ID**.
- Before `stop`, it inspects all project-labelled containers/networks/volumes and refuses unowned, unknown, unexpectedly named or mismatched resources. It does not use general-purpose container/prune commands.
- Tests verify the guard logic without contacting Docker. CI validates configuration, starts a disposable test stack, smoke-checks the web UI, and cleans up its own run.

## Explicit non-goals and restrictions

- **No application test cases are migrated to Python in Stage 1.** Existing Maven/JUnit, Python unittest, Bash integration and CI tests remain in place.
- **No local Kafka offset reset, SIGKILL recovery rehearsal or populated-schema Flyway drop is enabled by this controller.** Those tests retain their existing restrictions until destructive-test ownership and scenario isolation are separately implemented and verified.
- This tool does not authorize or modify the developer's persistent Compose project, real data or production resources.
- `start` builds the same application images as the base Compose; this does not establish a production deployment or real-browser acceptance.
- A successful mocked unit test does not establish Docker runtime correctness. Check the actual isolated-stack CI job or execute `create/start/status/stop` locally before relying on this setup.

## Failure analysis

Run `status RUN_ID` to see resource counts and application container status. The actual container names include the run ID, such as `clinic-test-<run_id>-clinic-server`; use `docker logs <container>` for read-only inspection. To rerun after an unsuccessful or interrupted startup, stop the owned run and allocate a **new run ID**; do not modify the manifest or relabel containers.

See [Test framework architecture](test-framework-architecture.md) and [ADR-0002](adr-0002-disposable-test-environments.md). The [Stage 2 local test runner](local-test-runner.md) now offers a common local/CI command to execute this sandbox and independently selectable unit tests. Future stages add independent API fixtures and safe opt-in fault injection after additional sandbox self-tests pass.
