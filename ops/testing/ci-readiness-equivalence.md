# QA-07: Readiness assertions P-053–P-059

The source authority is the protected
`.github/workflows/verify-clinic.yml`, whose Git blob SHA remains pinned
by the QA-07 ledger. The original CI remains unchanged.

The independent implementation is
`tests/system/scenarios/test_ci_readiness.py`, which uses
`tests/system/framework/readiness_parity.py`. The associated unit contract
suite is `tests/framework_tests/test_ci_readiness_contract.py`.

| ID | Original CI behavior | New independent evidence | Remaining distinction |
|---|---|---|---|
| P-053 | A rendered development Compose config has published ports | `test_ci_053_development_compose_exposes_local_ports` asserts a nonempty collection | Temporary committed-defaults environment, not active CI environment |
| P-054 | Every published host IP is `127.0.0.1` | `test_ci_054_development_compose_ports_bind_only_to_loopback` checks all rendered port mappings | Same invariant, different environment rendering |
| P-055 | `pg_isready` succeeds with configured user and database | `test_ci_055_owned_postgres_accepts_connections` executes the same command and checks readiness output | Distinct owned database; stronger output check |
| P-056 | `kafka-topics.sh --list` can contact `kafka:9092` | `test_ci_056_owned_kafka_accepts_client_connections` invokes the same CLI and treats nonzero exit as failure | Disposable broker; startup timing differs |
| P-057 | `curl --fail http://localhost/login` succeeds | `test_ci_057_owned_patient_login_page_responds` requires HTTP 200 | Dynamic loopback port and stricter HTTP status than curl without redirect following |
| P-058 | Basic-auth Camunda JSON query returns an entry with each expected process key | `test_ci_058_059_user_process_is_deployed`, `test_ci_058_059_dental_clinic_process_is_deployed` and `test_ci_058_059_lab_process_is_deployed` matches all three keys | Ephemeral credentials, dynamic test stack |
| P-059 | Original retry loop fails when a BPMN process never appears | Three parameterized test cases fail on any missing required key | Runner establishes bounded readiness beforehand; retry schedules differ |

## Preconditions and safety

P-053/054 render `docker compose config --format json` in a temporary
directory containing copies of only the committed development Compose
definition and `.env.example`, renamed to `.env`. No developer environment
files are modified, no containers are started, and no credentials are
printed. Variables defined in the template and ambient Compose variables
are excluded from the command environment.

P-055 through P-059 use the previously allocated test-only Compose
project. Before Docker CLI or HTTP operations, they verify its project
identity, current Docker daemon, labels and owned resources. They use
the generated test credentials and ephemeral loopback ports.

## Required CI evidence

The `compose-runtime` job must continue passing its original checks.
The `system-functional` job must produce green JUnit cases for the two
development configuration assertions, PostgreSQL, Kafka, login and three
individual BPMN keys. The framework suite must pass the read-only render
and fail-closed ownership contract tests.

The new checks are independently executed candidates, not an assertion
of full semantic identity. Both the development environment distinction
and the original retry behavior must be considered before formal sign-off.
All seven records remain `REVIEW_PENDING`, and removal of the original
CI assertions is not authorized.

## Explicit acceptance registration

The strict requirements tracer rejects unregistered pytest functions, and
its JUnit identity matching intentionally does not infer a base function
from parameterized suffixes. Each BPMN key therefore has its own test
function and JUnit identity. Eight new independent acceptance cases,
`AT-11` through `AT-18`, are registered in
`tests/contracts/acceptance.json` and verified by the framework
traceability self-tests. Seven earlier system cases and all four browser
cases retain their existing IDs and acceptance criteria.
