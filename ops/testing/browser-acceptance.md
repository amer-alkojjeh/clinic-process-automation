# Stage 5 — Real browser acceptance (Playwright/Chromium)

**Status:** Implemented on the isolated development branch; accept only after exact-commit CI confirms all four tests.
**Source basis:** Clinic client `UserController.java`, `SecurityConfig.java`, `UserService.java`, the Thymeleaf templates and Stage 4 functional contracts.
**Environment:** The Stage 1 disposable Compose stack. No public deployment, real patient data, real payments, external email delivery or destructive Kafka actions.

## Architecture and boundaries

```text
Developer / GitHub Actions
  scripts/test_runner.py browser [--test ...]
       |
       +-- verify dependencies, selector and owned Docker daemon
       +-- create unique disposable Compose stack + generated secrets
       +-- check both portal login endpoints and all Camunda definitions
       +-- pytest tests/browser/scenarios/
       |      |
       |      +-- tests/browser/conftest.py  (session, browser and screenshot fixtures)
       |      +-- tests/browser/framework.py (typed browser form actions)
       |      +-- real Chromium (headless by default)
       |      +-- separate patient/staff BrowserContexts (isolated cookies)
       |      +-- read-only API/PostgreSQL checks for persistent effects
       +-- save browser-junit.xml / browser-pytest.log / failure screenshot
       +-- verified cleanup of only this run's containers/network/volume
```

The `pytest` Playwright tests own **rendered UI behavior, DOM forms, real redirects, browser cookies, CSRF, identity boundaries and actual client-to-server interaction**. Existing Java JUnit tests own internal logic; system pytest tests own API, Camunda and Kafka/Persistence behavior; Bash retains the legacy destructive recovery and migration integration checks. A browser page can use a synthetic API fixture to set up a treatment, but its assertions must exercise the rendered UI. Backend state assertions provide evidence of persisted effects, not a substitute for UI assertions.

The web client loads a third-party tilt library from a CDN. Test contexts deliberately block **external requests** so portal acceptance does not depend on third-party availability; local `127.0.0.1` resources remain available. No mock treatment service, mocked browser clock or synthetic payment transaction is used.

## Tests and coverage

| Test ID | File | Verified interactions |
| --- | --- | --- |
| UI-01 | `test_patient_auth.py` | Anonymous redirect, actual browser registration/login, hidden CSRF requirement, HttpOnly/SameSite session cookie, patient appointment form, persisted request, patient logout |
| UI-02 | `test_clinic_decision.py` | Clinic staff login, queue/details, browser CSRF rejection, approval and confirmation buttons, independent patient login, accept appointment, notification view and read tracking |
| UI-03 | `test_staff_portal.py` | Admin login, browser staff creation, CSRF enforcement, staff account login, role-based denial, browser session revocation when disabled, rejected login, re-enabling, staff logout |
| UI-04 | `test_feedback_checkout_ui.py` | Real delayed feedback availability, rendered feedback form, submission/redirect, backend persistence, draft checkout display and explicit no-payment disclaimer, notification read action, cross-patient invoice denial |

Each test creates unique synthetic users and/or accounts. The four tests are independently selectable, with separate browser sessions per test. UI-04 deliberately polls the real appointment timer, bounded to 270 seconds; no fixed sleep or mocked time. The `clinic-server` appointment timer differs from the short simulated lab branch.

**Remaining scope:** Cross-browser (Firefox/WebKit), responsive/mobile visual acceptance, accessibility auditing, real email and payment integration, complete assertion-level Bash equivalence, and controlled local Kafka/Flyway recovery. Stage 5 does **not** make this a certified clinical system.

## Install and run locally

Use Python 3.10+ and Docker Compose 2.24.4+. On Windows, WSL2 with Docker Desktop WSL integration is the validated CI-like *target*, but execution on your own machine has not yet been verified.

~~~bash
python3 -m venv .venv
. .venv/bin/activate
python3 -m pip install -r tests/requirements-browser.txt
python3 -m playwright install --with-deps chromium

python3 scripts/test_runner.py doctor --scope browser

# All four real-browser tests in a fresh sandbox
python3 scripts/test_runner.py browser
# Or: make test-browser

# An independent file or function (each allocates its own sandbox)
python3 scripts/test_runner.py browser --test test_patient_auth.py
python3 scripts/test_runner.py browser --test test_clinic_decision.py
python3 scripts/test_runner.py browser --test test_staff_portal.py
python3 scripts/test_runner.py browser --test test_feedback_checkout_ui.py
python3 scripts/test_runner.py browser --test 'test_staff_portal.py::test_staff_role_admin_and_browser_session_revocation'

# Keep a failed test-owned environment for debugging; no automatic deletion:
python3 scripts/test_runner.py browser --preserve-on-failure
# When finished, use: python3 scripts/test_env.py stop RUN_ID
~~~

If a graphical desktop/display server exists, developers can run with `CLINIC_TEST_HEADED=1 python3 scripts/test_runner.py browser --test test_patient_auth.py`. Headless Chromium is the CI baseline.

The existing `make test-all` intentionally remains the faster Java/Python + API regression selection. It does **not** automatically install or run Chromium; `make test-browser` is the optional browser quality gate. CI runs both independently.

## Safety and debugging

- Browser tests **refuse** an absent, unowned or wrong-daemon sandbox. Their target URL is the existing Compose project's dynamically assigned `127.0.0.1` port, not an external hostname.
- `--test` accepts only files/functions committed under `tests/browser/scenarios/`. Invalid selectors are rejected before creating Docker resources.
- Patient and staff sessions are separate browser contexts with isolated cookies.
- The runner does not include credentials in its console commands or summaries; pytest saves private `tests/reports/<run>/browser-pytest.log` and `browser-junit.xml`.
- On failing browser tests a screenshot is saved after clearing password input values. Playwright's failure snapshots can expose input values: the runner also redacts generated synthetic passwords from browser logs and JUnit XML before uploading them. Request/response traces and HAR are **disabled** because they could contain synthetic credentials, internal tokens or session cookies.
- Any startup or test failure attempts to collect limited, redacted logs before **ownership-checked cleanup**; `--preserve-on-failure` retains only the test-owned stack if explicitly requested. Test artifacts do not contain real patient data.
- Browser scenario failures are not retried automatically: diagnose and rerun the specific file or test. GitHub CI only treats a run as green if all required jobs and the legacy regression succeed.

## Source and assertion parity policy

The previous [Stage 4 coverage map](system-functional-expansion.md) identifies which Bash areas remain authoritative. Stage 5 moves **rendered** authentication, staff, appointment, notification and checkout interactions into independent Playwright tests, while retaining the legacy Bash job intact. Do not remove any Bash assertion until the exact assertion and its negative path have an equivalent passing test and have been reviewed.

## External references

- [Official Playwright Python CI guide](https://playwright.dev/python/docs/ci)
- [Playwright Python release on PyPI](https://pypi.org/project/playwright/)

The optional browser dependency is pinned in `tests/requirements-browser.txt`. The CI job installs Chromium and its Linux dependencies using Playwright's supported CLI.
