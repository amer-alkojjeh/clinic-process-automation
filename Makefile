# Stage 2: one local/CI entrypoint, no implicit destructive recovery tests.
PYTHON ?= python3

.PHONY: test-doctor test-unit test-server test-client test-python test-framework test-sandbox test-all

test-doctor:
	$(PYTHON) scripts/test_runner.py doctor

test-unit:
	$(PYTHON) scripts/test_runner.py unit --suite all

test-server:
	$(PYTHON) scripts/test_runner.py unit --suite server

test-client:
	$(PYTHON) scripts/test_runner.py unit --suite client

test-python:
	$(PYTHON) scripts/test_runner.py unit --suite python

test-framework:
	$(PYTHON) scripts/test_runner.py unit --suite framework

test-sandbox:
	$(PYTHON) scripts/test_runner.py sandbox

test-all:
	$(PYTHON) scripts/test_runner.py all

# Stage 3: independent black-box system pilots (requires pytest).
.PHONY: test-system test-appointment test-lab

test-system:
	$(PYTHON) scripts/test_runner.py system

test-appointment:
	$(PYTHON) scripts/test_runner.py system --test test_appointment.py

test-lab:
	$(PYTHON) scripts/test_runner.py system --test test_lab_order.py

# Stage 5: optional real Chromium acceptance (requires browser dependencies).
.PHONY: test-browser test-browser-auth test-browser-clinic test-browser-staff test-browser-checkout

test-browser:
	$(PYTHON) scripts/test_runner.py browser

test-browser-auth:
	$(PYTHON) scripts/test_runner.py browser --test test_patient_auth.py

test-browser-clinic:
	$(PYTHON) scripts/test_runner.py browser --test test_clinic_decision.py

test-browser-staff:
	$(PYTHON) scripts/test_runner.py browser --test test_staff_portal.py

test-browser-checkout:
	$(PYTHON) scripts/test_runner.py browser --test test_feedback_checkout_ui.py

# Stage 6: actual dual-stack isolation (owns and cleans up both disposable runs).
.PHONY: test-parallel

test-parallel:
	$(PYTHON) scripts/test_parallel_isolation.py --output tests/reports/parallel-isolation.json

# Stage 6 QA-02/QA-07: explicit opt-in repeatability and legacy parity audit.
.PHONY: test-repeatability test-legacy-parity

test-repeatability:
	$(PYTHON) scripts/test_repeatability.py --repetitions 5

test-legacy-parity:
	$(PYTHON) scripts/test_legacy_parity.py --output tests/reports/legacy-parity.json
