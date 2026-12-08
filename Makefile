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
