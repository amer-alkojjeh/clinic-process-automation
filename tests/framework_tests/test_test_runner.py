"""Tests for the local/CI runner. No Maven, Java, HTTP or Docker is invoked."""
import importlib.util
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))
spec = importlib.util.spec_from_file_location("clinic_test_runner", SCRIPTS / "test_runner.py")
runner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runner)


class RunnerContractTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        previous = runner.REPORTS
        runner.REPORTS = Path(temp.name) / "reports"
        self.addCleanup(setattr, runner, "REPORTS", previous)

    def test_java_suite_uses_existing_maven_verify(self):
        self.assertEqual(runner.unit_command("server"),
                         ["mvn", "--batch-mode", "--no-transfer-progress",
                          "-f", "clinic-server/pom.xml", "verify"])
        self.assertIn("-Dtest=ProcessServiceLifecycleTest#completedAppointmentCannotBeCanceled",
                      runner.unit_command("server",
                                          "ProcessServiceLifecycleTest#completedAppointmentCannotBeCanceled"))
        self.assertIn("clinic-client/pom.xml", runner.unit_command("client"))
        with self.assertRaises(runner.RunnerError):
            runner.unit_command("server", "-DskipTests")

    def test_python_utility_and_framework_tests_are_not_conflated(self):
        util = runner.unit_command("python", "test_lab_ops_check.py")
        framework = runner.unit_command("framework", "test_test_env.py")
        self.assertEqual(util[0], sys.executable)
        self.assertIn("scripts", util)
        self.assertIn("tests/framework_tests", framework)
        self.assertIn("test_lab_ops_check.py", util)
        self.assertIn("test_test_env.py", framework)
        with self.assertRaises(runner.RunnerError):
            runner.unit_command("python", "../test_lab_ops_check.py")
        with self.assertRaises(runner.RunnerError):
            runner.unit_command("framework", "test_not_present.py")

    def test_run_command_rejects_zero_test_false_green(self):
        folder, _ = runner.new_report("unit")
        fake = subprocess.CompletedProcess(args=["python"], returncode=0,
                                           stdout="", stderr="Ran 0 tests in 0.000s\n\nOK\n")
        with patch.object(runner.subprocess, "run", return_value=fake):
            step = runner.run_command("python-framework", ["python"], folder)
        self.assertEqual(step["status"], "FAILED")
        self.assertEqual(step["exit_code"], 2)

    def test_log_secrets_redacted(self):
        folder, _ = runner.new_report("unit")
        fake = subprocess.CompletedProcess(args=["python"], returncode=1,
                                           stdout="token=synthetic-secret", stderr="failure")
        with patch.object(runner.subprocess, "run", return_value=fake):
            step = runner.run_command("java-server", ["mvn"], folder,
                                      hidden=("synthetic-secret",))
        log = (runner.ROOT / step["log"]).read_text()
        self.assertNotIn("synthetic-secret", log)
        self.assertIn("[REDACTED]", log)

    def test_unavailable_executable_returns_failed_result(self):
        folder, _ = runner.new_report("unit")
        with patch.object(runner.subprocess, "run",
                          side_effect=FileNotFoundError("missing")):
            step = runner.run_command("java-server", ["mvn"], folder)
        self.assertEqual(step["exit_code"], 127)

    def test_unit_suite_selection_and_aggregate_failure(self):
        with patch.object(runner, "run_command", side_effect=[
                {"name": "java-server", "status": "FAILED"},
                {"name": "java-client", "status": "PASSED"},
                {"name": "python-python", "status": "PASSED"},
                {"name": "python-framework", "status": "PASSED"},
        ]) as called:
            self.assertEqual(runner.run_units(), 1)
        self.assertEqual(called.call_count, 4)
        reports = list(runner.REPORTS.glob("*/summary.json"))
        self.assertEqual(len(reports), 1)
        self.assertEqual(json.loads(reports[0].read_text())["status"], "FAILED")
        with self.assertRaisesRegex(runner.RunnerError, "individual suite"):
            runner.run_units("all", "AnyTest")

    def test_port_rejects_non_local_or_fixed_mapping(self):
        manifest = {"run_id": "a1b2c3d4e5f6"}
        for port in ("0.0.0.0:12345", "127.0.0.1:0", "[::1]:8080",
                     "127.0.0.1:80 extra"):
            with patch.object(runner.test_env, "compose", return_value=port):
                with self.assertRaises(runner.RunnerError):
                    runner.published_port(manifest, "clinic-client", 8081)
        with patch.object(runner.test_env, "compose", return_value="127.0.0.1:32768"):
            self.assertEqual(runner.published_port(manifest, "clinic-server", 8080),
                             "http://127.0.0.1:32768")

    def test_sandbox_guard_precedes_any_network_call(self):
        manifest = {"run_id": "a1b2c3d4e5f6", "status": "running"}
        with patch.object(runner.test_env, "check_context"), patch.object(
                runner.test_env, "check_config"), patch.object(
                runner.test_env, "verify_objects", side_effect=runner.test_env.SandboxError(
                    "Unowned resource")), patch.object(runner, "published_port") as port:
            with self.assertRaisesRegex(runner.test_env.SandboxError, "Unowned"):
                runner.verify_sandbox(manifest)
            port.assert_not_called()
        with self.assertRaisesRegex(runner.RunnerError, "running"):
            runner.verify_sandbox({"status": "created"})

    def test_successful_sandbox_allocates_and_cleans_up(self):
        manifest = {"run_id": "a1b2c3d4e5f6", "status": "running"}
        with patch.object(runner.test_env, "create", side_effect=lambda: print(
                "a1b2c3d4e5f6")), patch.object(runner.test_env, "load",
                return_value=manifest), patch.object(runner.test_env, "start"), patch.object(
                runner.test_env, "stop") as stop, patch.object(
                runner, "verify_sandbox", return_value=["client /login: HTTP 200"]):
            self.assertEqual(runner.run_sandbox(), 0)
            stop.assert_called_once()
        data = json.loads(next(runner.REPORTS.glob("*/summary.json")).read_text())
        self.assertEqual(data["cleanup"], "PASSED")
        self.assertEqual(data["status"], "PASSED")

    def test_failed_sandbox_defaults_to_cleanup_but_can_be_preserved(self):
        manifest = {"run_id": "a1b2c3d4e5f6", "status": "running"}
        def create():
            print("a1b2c3d4e5f6")
        for preserve in (False, True):
            with self.subTest(preserve=preserve), patch.object(
                    runner.test_env, "create", side_effect=create), patch.object(
                    runner.test_env, "load", return_value=manifest), patch.object(
                    runner.test_env, "start"), patch.object(
                    runner.test_env, "stop") as stop, patch.object(
                    runner, "verify_sandbox", side_effect=runner.RunnerError(
                        "Expected test failure")), patch.object(runner, "capture_failure_evidence"):
                self.assertEqual(runner.run_sandbox(preserve_on_failure=preserve), 1)
                if preserve:
                    stop.assert_not_called()
                else:
                    stop.assert_called_once()

    def test_existing_sandbox_is_never_torn_down(self):
        manifest = {"run_id": "a1b2c3d4e5f6", "status": "running"}
        with patch.object(runner.test_env, "load", return_value=manifest), patch.object(
                runner.test_env, "start") as start, patch.object(
                runner.test_env, "stop") as stop, patch.object(
                runner, "verify_sandbox", return_value=["Camunda user_process: deployed"]):
            self.assertEqual(runner.run_sandbox(existing_id="a1b2c3d4e5f6"), 0)
            start.assert_not_called()
            stop.assert_not_called()


if __name__ == "__main__":
    unittest.main()
