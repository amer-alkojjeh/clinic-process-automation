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
from tests.system.framework.audit import assert_audit_row_immutable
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

    def test_audit_identity_query_is_exact_and_rejects_ambiguous_rows(self):
        inspector = PostgresInspector({"run_id": "unused"},
                                      {"POSTGRES_USER": "clinic", "POSTGRES_DB": "clinicdb"})
        with patch.object(inspector, "_select", return_value="19") as select:
            self.assertEqual(inspector.audit_event_id(
                "STAFF_ACCOUNT_CREATED", "CLINIC_STAFF", 31, 7), 19)
            sql = select.call_args.args[0]
            self.assertIn("target_id=31", sql)
            self.assertIn("actor_staff_id=7", sql)
            self.assertIn("outcome='SUCCESS'", sql)
        with patch.object(inspector, "_select", return_value="19\n20"):
            with self.assertRaisesRegex(AssertionError, "one uniquely"):
                inspector.audit_event_id("STAFF_ACCOUNT_CREATED", "CLINIC_STAFF", 31, 7)
        with self.assertRaises(ValueError):
            inspector.audit_event_id("STAFF_ACCOUNT_CREATED", "CLINIC_STAFF", True, 7)

    def test_audit_probe_requires_owned_stack_and_transactional_trigger_error(self):
        manifest = {"run_id": "synthetic"}
        values = {"POSTGRES_USER": "clinic", "POSTGRES_DB": "clinicdb"}
        import tests.system.framework.audit as probe
        with patch.object(probe.test_env, "check_context") as context, patch.object(
                probe.test_env, "check_config") as config, patch.object(
                probe.test_env, "verify_objects") as ownership, patch.object(
                probe.test_env, "compose") as command:
            assert_audit_row_immutable(manifest, values, 19)
            self.assertEqual(command.call_count, 2)
            self.assertEqual(context.call_count, 2)
            self.assertEqual(config.call_count, 2)
            self.assertEqual(ownership.call_count, 2)
            for args in [call.args[-1] for call in command.call_args_list]:
                self.assertIn("RAISE EXCEPTION 'AUDIT_MUTATION_NOT_REJECTED'", args)
                self.assertIn("SQLERRM <> 'Clinic audit events are append-only'", args)
                self.assertIn("WHERE id=19", args)
            self.assertIn("UPDATE clinic_audit_events", command.call_args_list[0].args[-1])
            self.assertIn("DELETE FROM clinic_audit_events", command.call_args_list[1].args[-1])
        with patch.object(probe.test_env, "compose") as command:
            with self.assertRaises(ValueError):
                assert_audit_row_immutable(manifest, values, "19; DROP TABLE users")
            command.assert_not_called()
        with patch.object(probe.test_env, "check_context", side_effect=probe.test_env.SandboxError(
                "wrong daemon")), patch.object(probe.test_env, "compose") as command:
            with self.assertRaises(probe.test_env.SandboxError):
                assert_audit_row_immutable(manifest, values, 19)
            command.assert_not_called()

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
