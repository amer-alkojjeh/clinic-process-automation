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


if __name__ == "__main__":
    unittest.main()
