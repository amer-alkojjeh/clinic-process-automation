# Local test runner — Stage 2

**Status:** Implemented independent unit and sandbox commands (Stage 2); two independently runnable pytest system pilots added in Stage 3. **Full Bash test parity not yet established.**

The runner is intentionally written in Python's standard library. The existing Java module suites remain in JUnit/Maven; the Python operations tests remain `unittest`. Stage 3 adds two `pytest` black-box system pilots; a browser E2E suite and the remaining system scenarios are later milestones.

## Prerequisites and supported environment

- Python 3.9+ (same `python3` used for operational utilities).
- Java 17 and Maven for Java suites. Match the GitHub Actions Java 17 environment where possible.
- Docker Engine or Docker Desktop and Docker Compose 2.24.4+ for sandbox smoke.
- POSIX shell and Make for the optional Makefile interface; the **Python command works without Make**.
- Windows developers should use WSL2 with Docker Desktop WSL integration until native Windows equivalence is tested.

The commands below run from the repository root.

~~~bash
python3 scripts/test_runner.py doctor
python3 scripts/test_runner.py unit --suite all
python3 scripts/test_runner.py unit --suite server
python3 scripts/test_runner.py unit --suite client
python3 scripts/test_runner.py unit --suite python
python3 scripts/test_runner.py unit --suite framework
~~~

Targeted local Java test without running the whole module suite:

~~~bash
python3 scripts/test_runner.py unit --suite server --test ProcessServiceLifecycleTest
python3 scripts/test_runner.py unit --suite server --test 'LabOrderServiceTest#duplicateCompletedEventDoesNotStartAnotherProcess'
~~~

Targeted existing Python file without running unrelated tests:

~~~bash
python3 scripts/test_runner.py unit --suite python --test test_lab_ops_check.py
python3 scripts/test_runner.py unit --suite framework --test test_test_env.py
~~~

The runner refuses nonexistent Python test filenames and considers a `unittest` run with **zero tests** a failure even if its process exits successfully. Java target selection is passed to Maven without invoking a shell.

## Isolated runtime smoke

~~~bash
# Create owned test stack, build and start it, check clinic-client and all
# three Camunda process definitions, then tear down ONLY that run.
python3 scripts/test_runner.py sandbox

# Run only frontend readiness or only Camunda deployment checks:
python3 scripts/test_runner.py sandbox --check client
python3 scripts/test_runner.py sandbox --check camunda

# Retain a FAILED test stack explicitly for local troubleshooting:
python3 scripts/test_runner.py sandbox --preserve-on-failure
# The error prints the sandbox run ID; stop it with:
python3 scripts/test_env.py stop RUN_ID

# Inspect an already running sandbox WITHOUT creating or deleting resources:
python3 scripts/test_runner.py sandbox --run-id RUN_ID --check camunda
~~~

`sandbox` verifies the actual Docker daemon identity, service configuration and resource ownership before HTTP requests. It uses only randomly assigned loopback ports from the owned Compose project; it does not use a developer's `.env` or default Compose project.

By default, the runner collects synthetic-stack failure diagnostics before invoking ownership-checked cleanup. If cleanup refuses or fails, the whole test result fails and the sandbox run ID is retained for investigation. The `--preserve-on-failure` option explicitly leaves the owned stack running; use it only in development.

**What `sandbox` currently proves:** both client login pages return HTTP 200; authenticated Camunda REST reports deployments of `user_process`, `dental_clinic_process` and `lab_process`. This is infrastructure and deployment readiness, **not yet functional patient workflow testing**.

## One-command non-destructive regression

~~~bash
python3 scripts/test_runner.py all
# or, if Make is installed:
make test-all
~~~

This now runs all existing independently selectable Java/Python unit suites followed by the two Stage 3 black-box pytest pilot scenarios in a disposable sandbox. It does **not** run the old sequential `compose-runtime` functional/recovery workflow, because those scripts still depend on shared `/tmp/clinic-ci-*` IDs, fixed ports and destructive state changes. Their CI job is preserved until assertion-level parity is proven.

The command `all` is the **non-destructive local selection**, including the initial system pilots; it is not a claim that every legacy CI integration/recovery scenario is safely runnable locally. `pytest` must first be installed as described in [the Stage 3 runbook](system-test-pilots.md).

## Independent system tests (Stage 3)

Install pinned pytest into a virtual environment and invoke the same runner locally or in CI:

~~~bash
python3 -m venv .venv
. .venv/bin/activate
python3 -m pip install -r tests/requirements-system.txt
python3 scripts/test_runner.py system --test test_appointment.py
python3 scripts/test_runner.py system --test test_lab_order.py
python3 scripts/test_runner.py system
~~~

Each invocation creates its own synthetic-data sandbox and runs the selected scenario(s) independently. See [Stage 3 pilots](system-test-pilots.md) for scope, timing, dependencies and remaining assertion-coverage gaps. `--preserve-on-failure` keeps a failed, owned sandbox for debugging.

## Debugging, reports and failure interpretation

Each invocation creates an ignored private report folder:

~~~text
tests/reports/<run>/
  summary.json               # PASSED or FAILED; selected suites and step outcomes
  java-server.log            # as applicable
  java-client.log
  python-python.log
  python-framework.log
  observations.txt           # sandbox HTTP/BPMN readiness
  sandbox-services.log       # only on owned sandbox failure
~~~

The runner records individual exit codes and durations, preserves stderr for failed unit tests and prints the final lines of a failing log. Sandbox logs are captured only after checking resource ownership; known generated secrets are redacted. These are development diagnostics, not a medical audit record.

A failing JUnit test can be investigated locally with IntelliJ/VS Code and rerun by class or method. A failing Python utility or framework test can be rerun by test file. If sandbox startup fails, the result records the run ID and cleanup status; use the [disposable stack runbook](disposable-local-test-stack.md) to investigate.

## CI parity and current coverage

The server/client and Python unit steps in `.github/workflows/verify-clinic.yml` invoke the same `scripts/test_runner.py unit` commands as local developers. The `sandbox-isolation` CI job invokes the same `scripts/test_runner.py sandbox` entrypoint and uploads sanitized result artifacts. The existing `compose-runtime` job remains unchanged as a legacy full-stack regression, including its **CI-only** Kafka offset reset protection.

**Stage 3:** [the two independent pytest pilots](system-test-pilots.md) now use API/Camunda/database adapters, fixtures and bounded waits. They do not yet establish complete assertion-level parity with Bash. Destructive recovery and migration checks remain unavailable to ordinary local execution. The next step is expanding verified scenario coverage.
