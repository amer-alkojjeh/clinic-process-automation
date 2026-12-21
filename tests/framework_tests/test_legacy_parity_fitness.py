"""QA-07 legacy baseline fitness tests; no Docker, Bash execution or network."""
import importlib.util
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
spec = importlib.util.spec_from_file_location("clinic_legacy_parity", SCRIPTS / "test_legacy_parity.py")
parity = importlib.util.module_from_spec(spec)
spec.loader.exec_module(parity)


class LegacyParityContracts(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        original = parity.CONTRACT
        self.contract = self.root / "tests/contracts/legacy-assertion-parity.json"
        self.contract.parent.mkdir(parents=True)
        self.contract.write_bytes(original.read_bytes())
        data = json.loads(original.read_text())
        paths = {e["path"] for e in data["legacy_sources"] + data["ci_sources"]}
        paths |= {e["target"] for e in data["entries"] if e["target"]}
        for relative in paths:
            output = self.root / relative
            output.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(parity.ROOT / relative, output)

    def verify(self):
        return parity.inspect(self.root, self.contract)

    def test_exact_repository_sources_and_selected_assertion_anchors_are_preserved(self):
        result = self.verify()
        self.assertEqual(result["legacy_sources_preserved"], 7)
        self.assertEqual(result["anchored_assertions_reviewed"], 81)
        self.assertEqual(len(result["protected_source_files"]), 13)
        self.assertEqual(result["protected_ci_workflows"], 6)
        self.assertEqual(result["anchor_status_counts"]["LEGACY_ONLY"], 0)
        self.assertEqual(result["anchor_status_counts"]["REVIEW_PENDING"], 62)
        self.assertEqual(result["anchor_status_counts"]["RELATED_ONLY"], 19)
        self.assertEqual(result["qa07_completion"], "INCOMPLETE")
        self.assertFalse(result["replacement_authorized"])

    def test_changed_legacy_script_fails_closed_even_if_unmapped(self):
        script = self.root / "scripts/verify-populated-schema-baseline.sh"
        script.write_text(script.read_text() + "\n# unreviewed source change\n")
        with self.assertRaisesRegex(parity.ParityError, "changed without parity review"):
            self.verify()

    def test_comment_or_blank_line_changes_do_not_invalidate_ci_contract(self):
        workflow = self.root / ".github/workflows/verify-clinic.yml"
        workflow.write_text("# CI notes only\n\n" + workflow.read_text())
        self.assertEqual(self.verify()["anchored_assertions_reviewed"], 81)

    def test_changed_ci_workflow_fails_closed(self):
        workflow = self.root / ".github/workflows/verify-clinic.yml"
        text = workflow.read_text()
        assert "docker build --file clinic-server/Dockerfile.ci" in text
        workflow.write_text(text.replace(
            "docker build --file clinic-server/Dockerfile.ci",
            "docker build --file clinic-server/Dockerfile.ci --no-cache", 1))
        with self.assertRaisesRegex(parity.ParityError, "without structural review"):
            self.verify()

    def test_missing_ci_step_fails_even_if_digest_is_rebaselined(self):
        workflow = self.root / ".github/workflows/verify-clinic.yml"
        text = workflow.read_text()
        assert "name: Verify PostgreSQL" in text
        revised = text.replace("name: Verify PostgreSQL", "name: Disabled PostgreSQL", 1)
        workflow.write_text(revised)
        ledger = json.loads(self.contract.read_text())
        ledger["ci_sources"][0]["ci_semantic_sha256"] = parity.ci_semantic_digest(revised)
        self.contract.write_text(json.dumps(ledger))
        with self.assertRaisesRegex(parity.ParityError, "reviewed CI step"):
            self.verify()

    def test_missing_assertion_in_ci_step_fails_even_if_digest_is_rebaselined(self):
        workflow = self.root / ".github/workflows/verify-clinic.yml"
        source = workflow.read_text()
        needle = 'assert data["status"] == "ok", data'
        assert needle in source
        revised = source.replace(needle, 'print(data["status"])', 1)
        workflow.write_text(revised)
        ledger = json.loads(self.contract.read_text())
        ledger["ci_sources"][0]["ci_semantic_sha256"] = parity.ci_semantic_digest(revised)
        self.contract.write_text(json.dumps(ledger))
        with self.assertRaisesRegex(parity.ParityError, "CI step assertion"):
            self.verify()

    def test_duplicate_ci_assertion_text_is_scoped_to_named_steps(self):
        ledger = json.loads(self.contract.read_text())
        duplicate = next(item for item in ledger["entries"]
                         if item["id"] == "P-073")
        self.assertEqual(duplicate["needle"],
                         next(item["needle"] for item in ledger["entries"]
                              if item["id"] == "P-080"))
        self.assertEqual(self.verify()["anchored_assertions_reviewed"], 81)

    def test_lost_assertion_anchor_is_not_silently_ignored(self):
        ledger = json.loads(self.contract.read_text())
        ledger["entries"][0]["needle"] = "this assertion no longer exists"
        self.contract.write_text(json.dumps(ledger))
        with self.assertRaises(parity.ParityError):
            self.verify()

    def test_changed_reviewed_legacy_line_number_is_blocked(self):
        ledger = json.loads(self.contract.read_text())
        anchored = next(entry for entry in ledger["entries"] if "source_line" in entry)
        anchored["source_line"] += 1
        self.contract.write_text(json.dumps(ledger))
        with self.assertRaisesRegex(parity.ParityError, "source line"):
            self.verify()

    def test_changed_reviewed_ci_step_is_blocked(self):
        ledger = json.loads(self.contract.read_text())
        anchored = next(entry for entry in ledger["entries"] if "ci_step" in entry)
        anchored["ci_step"] = "Unrelated step"
        self.contract.write_text(json.dumps(ledger))
        with self.assertRaisesRegex(parity.ParityError, "reviewed CI step"):
            self.verify()

    def test_missing_candidate_test_evidence_is_blocking(self):
        ledger = json.loads(self.contract.read_text())
        ledger["entries"][0]["target_excerpt"] = "this pytest evidence is gone"
        self.contract.write_text(json.dumps(ledger))
        with self.assertRaisesRegex(parity.ParityError, "Candidate test evidence"):
            self.verify()

    def test_all_candidate_evidence_fragments_must_remain_present(self):
        ledger = json.loads(self.contract.read_text())
        entry = next(item for item in ledger["entries"] if item["id"] == "P-018")
        entry["target_excerpts"] = [
            'matches = wait_until(matching, lambda entries: len(entries) == 1,',
            'assert notice["readAt"] is None',
        ]
        entry.pop("target_excerpt", None)
        self.contract.write_text(json.dumps(ledger))
        self.assertEqual(self.verify()["anchored_assertions_reviewed"], 81)
        ledger = json.loads(self.contract.read_text())
        ledger["entries"][17]["target_excerpts"][1] = "missing assertion evidence"
        self.contract.write_text(json.dumps(ledger))
        with self.assertRaisesRegex(parity.ParityError, "Candidate test evidence"):
            self.verify()

    def test_ci_operational_assertions_are_backed_by_script_tests(self):
        ledger = json.loads(self.contract.read_text())
        selected = [item for item in ledger["entries"]
                    if item["id"] in {"P-065", "P-070", "P-075"}]
        self.assertEqual(len(selected), 3)
        self.assertEqual({item["target"] for item in selected}, {
            "scripts/test_lab_operations_report.py",
            "scripts/test_lab_alert_dispatch.py",
            "scripts/test_lab_ops_check.py",
        })
        selected[0]["target_excerpts"] = ["missing operations assertion"]
        self.contract.write_text(json.dumps(ledger))
        with self.assertRaisesRegex(parity.ParityError, "Candidate test evidence"):
            self.verify()

    def test_rejects_duplicate_anchor_ids_and_unprotected_sources(self):
        ledger = json.loads(self.contract.read_text())
        ledger["entries"][1]["id"] = ledger["entries"][0]["id"]
        self.contract.write_text(json.dumps(ledger))
        with self.assertRaisesRegex(parity.ParityError, "duplicate"):
            self.verify()
        ledger = json.loads(parity.CONTRACT.read_text())
        ledger["legacy_sources"] = ledger["legacy_sources"][:-1]
        self.contract.write_text(json.dumps(ledger))
        with self.assertRaisesRegex(parity.ParityError, "All seven"):
            self.verify()


if __name__ == "__main__":
    unittest.main()
