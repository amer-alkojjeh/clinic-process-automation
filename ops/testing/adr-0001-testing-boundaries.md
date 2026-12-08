# ADR-0001 — Separate application correctness from external system verification

**Status:** Proposed
**Context baseline:** 1589780a20620d01632d7649cece17ca27f81c8c
**Related specification:** [test-framework-architecture.md](test-framework-architecture.md)

## Context

The repository has JUnit tests in two Java Maven modules, Python unittest checks for four operations utilities, a 690-line Bash end-to-end test and additional Bash and inline CI recovery scenarios. The tests pass in CI, but functional scenario orchestration, HTTP/DB/Kafka inspection and setup are interwoven.

## Proposed decision

- Retain Java/JUnit as owner of internal business rules, API/security components, delegates and BPMN contracts.
- Retain existing Python unittest operations checks without unnecessary conversion.
- Introduce Python pytest for independent **external black-box system scenarios**, with reusable fixtures, protocol adapters, cross-system assertions, bounded waiters and result collection.
- Introduce browser testing separately using a real browser runner; choose language/package tooling during implementation.
- Reduce Bash to reproducible infrastructure and small CLI wrappers after migrating and proving assertion-level test parity.
- Keep GitHub Actions as a consumer of locally runnable entrypoints, not the sole implementation of test cases.

Only introduce a protocol abstraction when it protects a concrete coupling boundary. Business expected outcomes belong to scenario assertions, not protocol adapters.

## Alternatives considered

1. **Keep one growing Bash suite**: least immediate work, but does not solve independent execution, reuse, portability or debugging.
2. **Move all system tests to Java**: possible and would reduce languages; however, it would not automatically resolve scenario coupling and may tie black-box tests to internal implementation. Reconsider if the Python pilot introduces unjustified complexity.
3. **Convert all existing tests immediately to pytest**: unnecessarily risky and would invalidate a passing baseline.

## Consequences / validation

Adds one test-framework dependency and explicit boundaries while preserving existing Java/unit and operations tests. Must demonstrate that independently runnable pilot scenarios reproduce existing Bash assertions, that API changes are isolated in adapters, and that both local and CI execution use the same test definitions. Do not remove old checks before these gates pass.
