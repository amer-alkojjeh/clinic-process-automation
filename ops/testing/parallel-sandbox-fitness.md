# QA-03 — Two live disposable Compose stacks

This fitness test uses the same Stage 1 owner-checked `test_env` and Stage 2
readiness runner as developers and CI. It runs **two independent sandbox
applications simultaneously** without destructive fault injection.

## What it checks

1. Allocate two distinct generated run IDs, Compose project names, ownership
   tokens, generated environment files and credentials.
2. Start the first stack and, while it remains running, start the second.
   Starting them sequentially avoids unnecessary concurrent Maven image builds.
3. Independently validate the Docker context/daemon, expected project services,
   labels and actual owned containers, networks and PostgreSQL volumes.
4. Require no resource-ID overlap, no duplicate host ports and four distinct
   `127.0.0.1` loopback-only browser/API ports.
5. Require both live stacks to serve the patient and staff logins and all three
   Camunda process definitions while both exist.
6. In a `finally` block, attempt to stop *only* the two allocated projects using
   the controller's owner/daemon/config checks; verify no project resources
   remain. Refuse success if ownership-checked cleanup fails.

Local command: `make test-parallel`. CI runs the same Python entrypoint from
the `sandbox-isolation` job. Sanitized outcome goes to
`tests/reports/parallel-isolation.json`; no credential values or patient data
are written to the report. CI preserves artifacts even when the check fails.

## Fail-closed boundaries and what this does not prove

Only the two generated test-owned projects are eligible for cleanup. The test
must *never* run general `docker prune`, remove a developer environment or
alter Kafka offsets. If safe cleanup refuses, investigate the two printed run
IDs; do not bypass the guard.

QA-03 verifies **resource-level** co-existence, distinct Kafka containers,
database volumes, networks, credentials and port bindings. It does not yet
prove simultaneous full patient workflows, Kafka consumer offset isolation
under message traffic, five repeated business-scenario executions (QA-02),
or compatibility with the user's own Windows/WSL2 installation. Those remain
separate acceptance criteria.

The pure contract tests under `tests/framework_tests/test_parallel_fitness.py`
inject collisions and cleanup failures without starting Docker. They are
automatically discovered by the existing framework runner.
