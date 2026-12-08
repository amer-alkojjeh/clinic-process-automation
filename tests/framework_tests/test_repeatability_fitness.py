"""QA-02 repeatability contracts: no Docker/HTTP/Maven calls are made."""
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))
spec = importlib.util.spec_from_file_location(
    "clinic_repeatability_fitness", SCRIPTS / "test_repeatability.py")
repeat = importlib.util.module_from_spec(spec)
spec.loader.exec_module(repeat)


class RepeatabilityContracts(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.temp = Path(tmp.name)
        self.calls = 0

    def fake_run(self, cleanup="PASSED", test="correct", fixed_id=None, **_kwargs):
        self.calls += 1
        folder, summary = repeat.test_runner.new_report("system")
        summary.update({"mode": "system", "system_test": repeat.TARGET,
                        "status": "PASSED", "cleanup": cleanup,
                        "sandbox_run_id": fixed_id or f"{self.calls:012x}",
                        "steps": [{"name": "sandbox-readiness", "status": "PASSED"},
                                  {"name": "system-pytest", "status": "PASSED",
                                   "exit_code": 0}]})
        repeat.test_runner.store_result(folder, summary)
        xml = ET.Element("testsuites")
        suite = ET.SubElement(xml, "testsuite")
        ET.SubElement(suite, "testcase",
                      classname=repeat.TEST_CLASS if test == "correct" else "unexpected",
                      name=repeat.TEST_NAME)
        ET.ElementTree(xml).write(folder / "system-junit.xml", encoding="utf-8")
        return 0

    def patched(self, fake=None, objects=None):
        return (
            patch.object(repeat.test_runner, "run_sandbox",
                         side_effect=fake or self.fake_run),
            patch.object(repeat.test_env, "prerequisites",
                         return_value=("default", "fake-daemon")),
            patch.object(repeat.test_env, "run_dir",
                         side_effect=lambda run_id: self.temp / ("absent-" + run_id)),
            patch.object(repeat.test_env, "docker_objects",
                         side_effect=objects or
                         (lambda manifest: {"container": [], "network": [], "volume": []})),
        )

    def run_with(self, count=5, fake=None, objects=None):
        from contextlib import ExitStack
        report_root = self.temp / "reports"
        original = repeat.test_runner.REPORTS
        with ExitStack() as stack:
            for item in self.patched(fake, objects):
                stack.enter_context(item)
            result = repeat.exercise(count, report_root)
        self.assertIs(repeat.test_runner.REPORTS, original)
        self.assertTrue((report_root / "qa02-summary.json").is_file())
        return result

    def test_exact_five_clean_independent_business_runs_pass(self):
        result = self.run_with()
        self.assertEqual(result["status"], "PASSED")
        self.assertEqual(len(result["iterations"]), 5)
        self.assertEqual(len({x["sandbox_run_id"] for x in result["iterations"]}), 5)
        self.assertEqual({x["result"] for x in result["iterations"]}, {"PASSED"})

    def test_fewer_than_five_is_incomplete_not_green(self):
        result = self.run_with(1)
        self.assertEqual(result["status"], "INCOMPLETE")
        self.assertEqual(len(result["iterations"]), 1)

    def test_duplicate_sandbox_identity_blocks_acceptance(self):
        result = self.run_with(fake=lambda **kwargs: self.fake_run(fixed_id="abcdef123456"))
        self.assertEqual(result["status"], "FAILED")
        self.assertEqual(len(result["iterations"]), 1)
        self.assertEqual(result["failure_type"], "FitnessError")

    def test_failed_cleanup_blocks_acceptance(self):
        result = self.run_with(fake=lambda **kwargs: self.fake_run(cleanup="FAILED"))
        self.assertEqual(result["status"], "FAILED")
        self.assertEqual(len(result["iterations"]), 0)

    def test_missing_or_unexpected_junit_blocks_acceptance(self):
        result = self.run_with(fake=lambda **kwargs: self.fake_run(test="other"))
        self.assertEqual(result["status"], "FAILED")

    def test_residual_docker_resource_blocks_acceptance(self):
        result = self.run_with(
            objects=lambda _manifest: {"container": ["still-running"], "network": [], "volume": []})
        self.assertEqual(result["status"], "FAILED")

    def test_parser_refuses_skips_and_extra_cases(self):
        xml = ET.Element("testsuite")
        case = ET.SubElement(xml, "testcase", classname=repeat.TEST_CLASS,
                             name=repeat.TEST_NAME)
        ET.SubElement(case, "skipped")
        path = self.temp / "junit.xml"
        ET.ElementTree(xml).write(path)
        with self.assertRaises(repeat.FitnessError):
            repeat.junit_outcome(path)
        xml.remove(case)
        ET.SubElement(xml, "testcase", classname=repeat.TEST_CLASS, name=repeat.TEST_NAME)
        ET.SubElement(xml, "testcase", classname=repeat.TEST_CLASS, name="test_other")
        ET.ElementTree(xml).write(path)
        with self.assertRaises(repeat.FitnessError):
            repeat.junit_outcome(path)


if __name__ == "__main__":
    unittest.main()
