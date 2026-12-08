"""Self-tests for system test contracts. They never use Docker or real HTTP."""
import base64
import hashlib
import hmac
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

from tests.system.framework.clients import ClinicApi, ApiFailure
from tests.system.framework.database import PostgresInspector
from tests.system.framework.workflow import WorkflowDriver, wait_until
import test_runner


class SystemFrameworkContractTests(unittest.TestCase):
    def setUp(self):
        self.values = {
            "CLINIC_INTERNAL_TOKEN": "synthetic-token",
            "CLINIC_STAFF_ASSERTION_SECRET": "A" * 64,
        }

    def test_staff_signature_binds_actor_method_and_path(self):
        api = ClinicApi("http://127.0.0.1:8000", self.values)
        with patch("tests.system.framework.clients.time.time", return_value=1700000000):
            signed = api._headers("POST", "/client/treatments/12/clinic-review", 42)
        self.assertEqual(signed["X-Clinic-Staff-Id"], "42")
        self.assertEqual(signed["X-Clinic-Staff-Timestamp"], "1700000000")
        expected = hmac.new(
            b"A" * 64,
            b"42\n1700000000\nPOST\n/client/treatments/12/clinic-review",
            hashlib.sha256,
        ).digest()
        self.assertEqual(signed["X-Clinic-Staff-Signature"],
                         base64.urlsafe_b64encode(expected).rstrip(b"=").decode())
        self.assertEqual(signed["X-Clinic-Internal-Token"], "synthetic-token")

    def test_client_refuses_unknown_routes_and_bad_staff_ids(self):
        api = ClinicApi("http://127.0.0.1:8000", self.values)
        with self.assertRaises(ValueError):
            api.get("/engine-rest/task")
        with self.assertRaises(ValueError):
            api._headers("GET", "/client/clinic/treatments", actor_id=0)

    def test_postgres_inspector_rejects_non_numeric_identity(self):
        inspector = PostgresInspector({"run_id": "unused"},
                                      {"POSTGRES_USER": "clinic", "POSTGRES_DB": "clinicdb"})
        for value in ("1;DROP TABLE users", True, 0, -1):
            with self.subTest(value=value), self.assertRaises(ValueError):
                inspector.lab_orders(value)

    def test_polling_succeeds_and_times_out_with_observation(self):
        samples = iter([None, [], ["ready"]])
        self.assertEqual(wait_until(lambda: next(samples), lambda x: x == ["ready"],
                                    label="readiness", timeout=1, interval=0.0001),
                         ["ready"])
        with self.assertRaisesRegex(AssertionError, "last observation"):
            wait_until(lambda: "queued", lambda x: x == "done",
                       label="lab completion", timeout=0.002, interval=0.001)
        with self.assertRaises(ValueError):
            wait_until(lambda: None, lambda x: True,
                       label="invalid", timeout=0)

    def test_system_test_selection_refuses_traversal_or_unknown(self):
        for value in ("../test_appointment.py", "test_missing.py",
                      "--override-ini=foo", "test_appointment.py::bad",
                      "test_appointment.py/../../secret"):
            with self.subTest(value=value), self.assertRaises(test_runner.RunnerError):
                test_runner.system_command(value)
        command = test_runner.system_command("test_appointment.py")
        self.assertIn("tests/system/scenarios/test_appointment.py", command)
        with tempfile.TemporaryDirectory() as work:
            output = test_runner.system_command("all", Path(work))
            self.assertTrue(any(x.startswith("--junitxml=") for x in output))

    def test_test_runner_blocks_bad_selection_before_allocating_docker(self):
        with patch.object(test_runner.test_env, "create") as create:
            with self.assertRaises(test_runner.RunnerError):
                test_runner.run_sandbox(system_test="../test_appointment.py")
            create.assert_not_called()


if __name__ == "__main__":
    unittest.main()
