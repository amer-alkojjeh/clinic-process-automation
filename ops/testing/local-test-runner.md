# Local test runner — Stage 2

**Status:** Local unit/sandbox runner implemented (Stage 2), independent pytest functional scenarios added (Stages 3–4), and optional real-browser acceptance added (Stage 5). **Full Bash assertion parity not yet established.**

The runner is intentionally written in Python's standard library. The existing Java module suites remain in JUnit/Maven; the Python operations tests remain `unittest`. Stages 3–4 add independent `pytest` black-box functional scenarios. Browser E2E and controlled destructive recovery remain future milestones.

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

This now runs all existing independently selectable Java/Python unit suites followed by the Stage 3 and Stage 4 black-box pytest scenarios in a disposable sandbox. It does **not** run the old sequential `compose-runtime` functional/recovery workflow, because those scripts still depend on shared `/tmp/clinic-ci-*` IDs, fixed ports and destructive state changes. Their CI job is preserved until assertion-level parity is proven.

The command `all` is the **non-destructive local selection**, including the expanded functional system tests; it is not a claim that every legacy CI integration/recovery scenario is safely runnable locally. `pytest` must first be installed as described in [the Stage 3 runbook](system-test-pilots.md).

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

Each invocation creates its own synthetic-data sandbox and runs the selected scenario(s) independently. See [Stage 3 pilots](system-test-pilots.md) and [Stage 4 functional expansion](system-functional-expansion.md) for timing, scope and remaining assertion-coverage gaps. `--preserve-on-failure` keeps a failed, owned sandbox for debugging.

## Real-browser acceptance (Stage 5, optional)

The separate [Playwright Chromium suite](browser-acceptance.md) executes rendered patient/staff portal flows. It requires the optional pinned Python dependencies and a local Chromium installation:

~~~bash
python3 -m pip install -r tests/requirements-browser.txt
python3 -m playwright install --with-deps chromium
python3 scripts/test_runner.py doctor --scope browser

python3 scripts/test_runner.py browser
python3 scripts/test_runner.py browser --test test_patient_auth.py
python3 scripts/test_runner.py browser --test test_staff_portal.py
# Or make test-browser, make test-browser-auth, make test-browser-staff
~~~

`--run-id RUN_ID` verifies an existing owned stack without deleting it; `--preserve-on-failure` allows manual debugging of newly owned test resources. The browser test runner uses the same restricted source-file selectors, per-run reports, dynamically published localhost ports and verified cleanup as the API suite. `CLINIC_TEST_HEADED=1` runs Chromium in headed mode when a desktop display is available.

**The original `make test-all` does not run Chromium.** Browser acceptance is a separate, optional local quality gate and an explicit CI job, so API/unit tests stay available when Playwright is not installed.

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

**Stage 4:** The [expanded independent functional suite](system-functional-expansion.md) covers alternative appointment decisions, staff roles, notifications, feedback and checkout alongside the [Stage 3 pilots](system-test-pilots.md). It does not establish full assertion-level parity with Bash. Destructive recovery and migration checks remain unavailable to ordinary local execution; next steps cover browser acceptance, traceability and controlled recovery.
