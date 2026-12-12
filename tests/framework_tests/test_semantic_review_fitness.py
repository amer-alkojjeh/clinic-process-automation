"""QA-07 first-pass semantic review ledger consistency (no Docker/network).

This suite checks traceability of source-level findings, not equivalence.
"""
import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]
LEDGER = ROOT / "tests/contracts/legacy-assertion-parity.json"
AUDIT = ROOT / "tests/contracts/qa07-semantic-review.json"

class SemanticReviewFitness(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ledger = json.loads(LEDGER.read_text(encoding="utf-8"))
        cls.review = json.loads(AUDIT.read_text(encoding="utf-8"))
        cls.by_id = {entry["id"]: entry for entry in cls.review["entries"]}

    def test_exactly_81_source_anchors_have_unique_accountable_findings(self):
        expected = {e["id"]: e for e in self.ledger["entries"]}
        self.assertEqual(len(expected), 81)
        self.assertEqual(len(self.review["entries"]), 81)
        self.assertEqual(set(self.by_id), set(expected))
        for key, audited in self.by_id.items():
            entry = expected[key]
            self.assertEqual(audited["legacy_source"], entry["source"])
            self.assertEqual(audited["legacy_assertion"], entry["needle"])
            self.assertEqual(audited["independent_target"], entry["target"])
            self.assertEqual(audited["review_level"], entry["status"])
            self.assertEqual(audited["evidence_excerpt"],
                entry.get("target_excerpts") or [entry["target_excerpt"]])
            self.assertGreaterEqual(len(audited["source_level_finding"]), 35)
            self.assertGreaterEqual(len(audited["remaining_gate"]), 60)

    def test_mocks_are_not_silently_counted_as_integration_candidates(self):
        self.assertEqual(
            {e["id"] for e in self.review["entries"]
             if e["review_level"] == "RELATED_ONLY"},
            {f"P-{index:03d}" for index in range(63, 82)},
        )
        self.assertEqual(
            len([e for e in self.review["entries"]
                 if e["review_level"] == "REVIEW_PENDING"]), 62)

    def test_first_pass_never_certifies_replacement(self):
        self.assertEqual(self.review["schema_version"], 1)
        self.assertEqual(self.review["audit_status"], "FIRST_PASS_OPEN")
        self.assertEqual(self.review["equivalence_certified"], 0)
        self.assertFalse(self.review["legacy_deletions_authorized"])
        self.assertEqual(len(self.review["known_crosscutting_gaps"]), 6)

    def test_auxiliary_ci_gates_fail_closed_for_non_successful_dependencies(self):
        for path in (
            ".github/workflows/qa07-flyway-rehearsal.yml",
            ".github/workflows/qa07-live-kafka.yml",
            ".github/workflows/qa07-kafka-broker-restart.yml",
            ".github/workflows/qa07-queued-order-recovery.yml",
            ".github/workflows/qa07-kafka-crash-window.yml",
        ):
            with self.subTest(path=path):
                workflow = (ROOT / path).read_text(encoding="utf-8")
                self.assertIn('if [ "$state" = "completed:success" ]; then',
                              workflow)
                self.assertIn('completed:*)', workflow)

if __name__ == "__main__":
    unittest.main()
