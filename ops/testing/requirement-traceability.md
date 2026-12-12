# Stage 6 — Conservative requirement traceability

The versioned contract `tests/contracts/acceptance.json` maps **all 7 standalone
system pytest cases and all 4 browser pytest cases** to source-level function IDs.
`scripts/test_traceability.py` validates that every named function exists and
that every discovered top-level test function has exactly one contract.

Run locally after a full suite:

```bash
python3 scripts/test_runner.py system
python3 scripts/test_traceability.py --suite system \
  --junit tests/reports/RUN_ID/system-junit.xml \
  --output tests/reports/RUN_ID/system-traceability.json --require-pass
```

The same command works for browser tests by changing `system` to `browser`.
The GitHub workflow invokes these commands and uploads the machine-readable
report with other artifacts. The standalone validation self-tests are included
in the existing framework unit-test discovery. Targeted single-case executions
must produce `INCOMPLETE` rather than a false complete-suite pass.

Each case status is `PASSED`, `FAILED`, `ERROR`, `SKIPPED` or `NOT_RUN`.
The suite result is `PASSED` only if **all mapped cases** passed and no unknown
JUnit cases were observed. Unexpected, duplicate or unparseable evidence fails
closed. Reports include test identities and criteria, never raw assertion
messages, patient data or credentials.

**Scope is deliberately limited:** these contracts describe existing
independently executable API/system and real Chromium browser scenarios.
They do not certify Java test coverage, Bash-to-pytest assertion equivalence,
destructive recovery, security assessment, real lab fulfilment, billing,
production requirements, or manual acceptance. Full requirement inventory,
failure-cause classification, broader architectural fitness checks, local
developer-machine verification and complete coverage parity remain open.
