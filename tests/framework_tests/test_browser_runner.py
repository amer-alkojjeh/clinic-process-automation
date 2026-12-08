"""Stage 5 browser runner contracts. Unit tests never launch Docker/Chromium."""
import importlib.util
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))
spec = importlib.util.spec_from_file_location("clinic_browser_runner", SCRIPTS / "test_runner.py")
runner = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runner)


class BrowserRunnerContracts(unittest.TestCase):
    def test_select_known_browser_test_and_optional_function(self):
        command = runner.browser_command("test_patient_auth.py")
        self.assertIn("tests/browser/scenarios/test_patient_auth.py", command)
        method = runner.browser_command(
            "test_staff_portal.py::test_staff_role_admin_and_browser_session_revocation")
        self.assertIn("tests/browser/scenarios/test_staff_portal.py::"
                      "test_staff_role_admin_and_browser_session_revocation", method)
        with tempfile.TemporaryDirectory() as work:
            full = runner.browser_command("all", Path(work))
            self.assertIn("tests/browser/scenarios", full)
            self.assertTrue(any(x.startswith("--junitxml=") for x in full))

    def test_invalid_selector_rejected_before_resource_allocation(self):
        for value in ("../test_patient_auth.py", "/etc/passwd", "--override-ini=foo",
                      "test_missing.py", "test_patient_auth.py/../../secret",
                      "test_patient_auth.py::not_a_test"):
            with self.subTest(value=value), self.assertRaises(runner.RunnerError):
                runner.browser_command(value)
        with patch.object(runner.test_env, "create") as allocate:
            with self.assertRaises(runner.RunnerError):
                runner.run_sandbox(browser_test="../test_patient_auth.py")
            allocate.assert_not_called()

    def test_rejects_mixed_modes_before_docker(self):
        with patch.object(runner.test_env, "create") as allocate:
            with self.assertRaisesRegex(runner.RunnerError, "separately"):
                runner.run_sandbox(system_test="all", browser_test="all")
            allocate.assert_not_called()

    def test_browser_is_not_an_implicit_unit_suite(self):
        self.assertNotIn("browser", runner.UNIT_SUITES)
        with self.assertRaises(runner.RunnerError):
            runner.unit_command("browser")

    def test_generated_credentials_redacted_from_diagnostic_artifacts(self):
        for example in ("synthetic-only-bUyZWJGQ2HlQhVlz",
                        "Synthetic-browser-vU9gJb9x0AVSlE1wRRM",
                        "Synthetic-Q8tnYx_7N4tzG1"):
            self.assertNotIn(example, runner.redact_synthetic_credentials(
                "input value: " + example))

        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            xml_path = folder / "browser-junit.xml"
            source = "synthetic-only-bUyZWJGQ2HlQhVlz"
            xml_path.write_text("<testsuite><failure>" + source +
                                "</failure></testsuite>", encoding="utf-8")
            from subprocess import CompletedProcess
            completed = CompletedProcess(args=["python"], returncode=1,
                                         stdout="password=" + source, stderr="")
            with patch.object(runner.subprocess, "run", return_value=completed):
                result = runner.run_command("browser-pytest", ["python"], folder)
            self.assertEqual(result["status"], "FAILED")
            self.assertNotIn(source, (folder / "browser-pytest.log").read_text())
            self.assertNotIn(source, xml_path.read_text())
            self.assertIn("[REDACTED-TEST-CREDENTIAL]", xml_path.read_text())


if __name__ == "__main__":
    unittest.main()
