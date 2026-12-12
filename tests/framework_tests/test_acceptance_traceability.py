"""Independent Stage 6 traceability self-tests; no Docker or network required."""
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
spec = importlib.util.spec_from_file_location("clinic_traceability", SCRIPTS / "test_traceability.py")
tr = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tr)


class TraceabilityContracts(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        contract = json.loads((SCRIPTS.parent / "tests/contracts/acceptance.json").read_text())
        self.cases = contract["cases"]
        target = self.root / "tests/contracts/acceptance.json"
        target.parent.mkdir(parents=True)
        target.write_text(json.dumps(contract))
        files = {}
        for case in self.cases:
            path, function = case["nodeid"].split("::")
            files.setdefault(path, []).append(function)
        for file, functions in files.items():
            path = self.root / file
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("\n".join(f"def {name}():\n    pass\n" for name in functions))

    def make_xml(self, suite, outcomes=None, unexpected=False):
        root = ET.Element("testsuites")
        group = ET.SubElement(root, "testsuite")
        for case in self.cases:
            if case["suite"] != suite:
                continue
            path, method = case["nodeid"].split("::")
            node = ET.SubElement(group, "testcase", classname=path[:-3].replace("/", "."),
                                 name=method, time="0.5")
            if outcomes and case["id"] in outcomes:
                ET.SubElement(node, outcomes[case["id"]]).text = "SECRET TEST DIAGNOSTIC"
        if unexpected:
            ET.SubElement(group, "testcase", classname="tests.system.scenarios.unknown", name="test_unknown")
        path = self.root / "junit.xml"
        ET.ElementTree(root).write(path)
        return path

    def test_exact_contract_matches_functions(self):
        self.assertEqual(len(tr.load_contract(self.root)), 19)
        (self.root / "tests/system/scenarios/test_extra.py").write_text("def test_extra(): pass\n")
        with self.assertRaisesRegex(tr.TraceabilityError, "unmapped"):
            tr.load_contract(self.root)

    def test_system_and_browser_success_are_independent(self):
        system = tr.report("system", self.make_xml("system"), self.root)
        self.assertEqual(system["status"], "PASSED")
        self.assertEqual(system["counts"]["PASSED"], 15)
        browser = tr.report("browser", self.make_xml("browser"), self.root)
        self.assertEqual(browser["status"], "PASSED")
        self.assertEqual(browser["counts"]["PASSED"], 4)

    def test_missing_and_skipped_never_count_as_passed(self):
        missing = tr.report("browser", self.root / "missing.xml", self.root)
        self.assertEqual(missing["status"], "INCOMPLETE")
        self.assertEqual(missing["counts"]["NOT_RUN"], 4)
        skipped = tr.report("system", self.make_xml("system", {"AT-04": "skipped"}), self.root)
        self.assertEqual(skipped["status"], "INCOMPLETE")

    def test_failure_unexpected_and_redaction(self):
        failed = tr.report("system", self.make_xml("system", {"AT-05": "failure"}, True), self.root)
        self.assertEqual(failed["status"], "FAILED")
        self.assertEqual(len(failed["unexpected_test_cases"]), 1)
        self.assertNotIn("SECRET TEST DIAGNOSTIC", json.dumps(failed))

    def test_invalid_contract_and_xml_are_rejected(self):
        path = self.root / "tests/contracts/acceptance.json"
        contract = json.loads(path.read_text())
        contract["cases"][0]["nodeid"] = "../outside.py::test_oops"
        path.write_text(json.dumps(contract))
        with self.assertRaises(tr.TraceabilityError):
            tr.load_contract(self.root)
        contract["cases"][0] = self.cases[0]
        path.write_text(json.dumps(contract))
        bad = self.root / "broken.xml"
        bad.write_text("<testsuite><testcase")
        with self.assertRaises(tr.TraceabilityError):
            tr.report("system", bad, self.root)


if __name__ == "__main__":
    unittest.main()
