# Stage 6 — QA-02 five clean business-scenario repetitions

**Acceptance scope:** the independently executable AT-04 confirmed-appointment
scenario, not the entire application or browser suite.

The `scripts/test_repeatability.py` fitness gate invokes the **existing**
`test_runner.run_sandbox(system_test=...)` entrypoint five times. Each call
allocates a distinct owned disposable Docker project, uses its own generated
environment and synthetic patient, exercises real REST/Camunda workflow behavior
and runs the same pytest function as developers and CI.

Each repetition must provide all of the following:

- Exit code zero, a successful system runner summary, and an explicit
  `cleanup: PASSED` disposition
- A JUnit XML file containing **exactly one** executed, successful
  `tests.system.scenarios.test_appointment::test_confirmed_appointment_is_correlated_and_owned`
  test (no extra, skipped, failed or errored cases)
- A distinct sandbox run ID and a distinct evidence-report ID
- No remaining sandbox run directory, test-owned Docker containers, networks or
  volumes, and an unchanged Docker context/daemon identity

Each of the five repetitions starts from a fresh stack. A pass in a previous
iteration cannot be reused, and an unsuccessful repetition cannot be silently
retried. Partial execution (1–4 repetitions), failed setup/teardown, missing
evidence or a resource leak **cannot** count as QA-02 success.

## Run locally

Requires the same prerequisites as the Stage 3 system tests: Python 3.10+,
Docker Compose 2.24.4+, Docker Desktop/Engine and
`pip install -r tests/requirements-system.txt`.

```bash
make test-repeatability
# Equivalent:
python3 scripts/test_repeatability.py --repetitions 5
```

Debugging with `--repetitions 1` is possible, but it deliberately returns an
`INCOMPLETE` verdict and non-zero status; it is not acceptance.

Each invocation writes private reports under
`tests/reports/qa02-<random>/`, including five isolated runner subfolders
and a sanitized `qa02-summary.json` verdict. GitHub Actions uses the same
entrypoint in a separate `repeatability` job after browser verification, and
uploads its reports even on failure. There are no Kafka offset resets,
database-history drops, external services or real clinical records involved.

## Limitations and following gates

This check proves repeatability for **one** defined business scenario under
five fresh application deployments. It does not claim that every system/browser
scenario is repeatable, nor test real Kafka message traffic under simultaneous
stacks. QA-03 separately established resource-level concurrent-stack
isolation. Full QA-07 Bash assertion equivalence, fault-injection safety,
Windows/WSL2 local verification, security and production readiness remain open.
