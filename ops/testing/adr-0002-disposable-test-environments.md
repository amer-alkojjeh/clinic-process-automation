# ADR-0002 — Require verifiable disposable ownership for destructive tests

**Status:** Proposed; mandatory precondition before local destructive testing
**Context baseline:** 1589780a20620d01632d7649cece17ca27f81c8c
**Related specification:** [test-framework-architecture.md](test-framework-architecture.md)

## Context

Current Compose configuration uses fixed container names and published ports. Integration tests share /tmp IDs. Some Bash scripts stop Kafka or clinic-server, issue SIGKILL, reset consumer offsets, or drop Flyway schema history; one migration rehearsal edits .env. These actions must not affect a developer's normal database or broker.

The crash-window script currently refuses offset reset unless GITHUB_ACTIONS=true and CLINIC_ALLOW_OFFSET_RESET_IN_CI=1. This is a valuable guard, not a portable local sandbox check.

## Proposed decision

1. Build a test-only Compose environment with unique per-run project identity, isolated ephemeral volumes/networks, generated credentials and non-conflicting host ports.
2. Have the framework create a private ownership manifest and validate **actual Docker labels/resource IDs** before destructive operations. Refuse on missing/mismatched ownership, unrecognized containers, existing shared volumes or uncertain target.
3. Require a second explicit opt-in for crash/offset-reset/schema-destruction tests. A user-supplied environment variable never substitutes for ownership verification.
4. Generate test-specific environment files. Never edit the repository's normal .env or assume /tmp/clinic-ci-* belongs to this run.
5. Collect sanitized failure artifacts before teardown and support deliberate preservation for debugging; cleanup only resources verifiably owned by that run.
6. Preserve current CI-only crash-window restrictions until verified replacement safeguards exist. Never advise impersonating GitHub Actions to run destructive tests locally.

## Rejected alternatives

- Reuse the default Compose project and assume all local resources are disposable.
- Treat GITHUB_ACTIONS=true or an opt-in flag alone as proof of resource ownership.
- Use docker compose down --volumes or broad Docker cleanup without verifying exact project ownership.

## Verification before acceptance

Test must refuse: running against the standard developer Compose project, a persistent PostgreSQL volume, a Kafka group not belonging to the generated sandbox, a tampered/absent ownership manifest, and an interrupted setup with partial resources. Verify normal completion, abort and concurrent runs clean up only their own resources. Until then, recovery tests remain CI-restricted.
