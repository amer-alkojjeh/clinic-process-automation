"""Shared fixtures for independently selected black-box system cases.

Only run through the ownership-verifying test runner. Each case creates
synthetic records in the dedicated disposable Compose project.
"""
from pathlib import Path
import os
import sys

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import test_env
from tests.system.framework.clients import CamundaApi, ClinicApi
from tests.system.framework.database import PostgresInspector
from tests.system.framework.workflow import WorkflowDriver


@pytest.fixture(scope="session")
def sandbox():
    run_id = os.environ.get("CLINIC_TEST_RUN_ID")
    if not run_id:
        pytest.fail("System tests require an owned CLINIC_TEST_RUN_ID from test_runner.py")
    try:
        manifest = test_env.load(run_id)
        if manifest.get("status") != "running":
            pytest.fail("System tests require a running disposable sandbox")
        test_env.check_context(manifest)
        test_env.check_config(manifest)
        test_env.verify_objects(manifest, present=True)
    except test_env.SandboxError as exc:
        pytest.fail("Sandbox ownership validation failed: " + str(exc))
    return manifest


@pytest.fixture(scope="session")
def values(sandbox):
    path = test_env.run_dir(sandbox["run_id"]) / "test.env"
    return dict(line.split("=", 1) for line in path.read_text().splitlines()
                if line and not line.startswith("#") and "=" in line)


@pytest.fixture(scope="session")
def api(sandbox, values):
    base = test_env.compose(sandbox, "port", "clinic-server", "8080")
    if not base.startswith("127.0.0.1:"):
        pytest.fail("Clinic API was not published exclusively to loopback")
    return ClinicApi("http://" + base, values)


@pytest.fixture(scope="session")
def camunda(sandbox, values):
    base = test_env.compose(sandbox, "port", "clinic-server", "8080")
    if not base.startswith("127.0.0.1:"):
        pytest.fail("Camunda API was not published exclusively to loopback")
    return CamundaApi("http://" + base, values)


@pytest.fixture(scope="session")
def database(sandbox, values):
    return PostgresInspector(sandbox, values)


@pytest.fixture
def driver(api):
    return WorkflowDriver(api)


@pytest.fixture(scope="session")
def staff_id(api, values):
    return api.bootstrap_staff_id(values)
