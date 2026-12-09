import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import importlib.util

spec = importlib.util.spec_from_file_location(
    "lab_dlt_replay", Path(__file__).with_name("replay-lab-dead-letter.py"))
replay = importlib.util.module_from_spec(spec)
spec.loader.exec_module(replay)
ORDER = "550e8400-e29b-41d4-a716-446655440000"
EVENT = {"orderId": ORDER, "treatmentId": 42, "treatmentType": "Teeth Whitening"}
ROW = {"treatment_id": 42, "treatment_type": "Teeth Whitening", "status": "QUEUED"}


class DeadLetterReplayTest(unittest.TestCase):
    def test_strict_corrected_event_contract(self):
        self.assertEqual(replay.parse_event(json.dumps(EVENT)), EVENT)
        for replacement in [
            dict(EVENT, treatmentId=True),
            dict(EVENT, orderId="not-a-uuid"),
            dict(EVENT, treatmentType="  "),
            dict(EVENT, treatmentId=-1),
            dict(EVENT, extra="unrecognized"),
        ]:
            with self.subTest(replacement=replacement):
                with self.assertRaises(replay.ReplayError):
                    replay.parse_event(json.dumps(replacement))

    def test_rejects_source_with_conflicting_order_identity(self):
        source = json.dumps(dict(EVENT, orderId="550e8400-e29b-41d4-a716-446655440001"))
        with self.assertRaises(replay.ReplayError):
            replay.validate_source(source, EVENT, True)

    def test_requires_manual_override_for_malformed_source(self):
        with self.assertRaises(replay.ReplayError):
            replay.validate_source("{not-json", EVENT, False)
        replay.validate_source("{not-json", EVENT, True)

    def test_allows_corrected_type_when_identity_matches(self):
        replay.validate_source(json.dumps(dict(EVENT, treatmentType="wrong")),
                               EVENT, False)

    def test_refuses_completed_or_processing_orders(self):
        for state in ("LAB_WORKFLOW_COMPLETED", "PROCESSING"):
            with self.subTest(state=state):
                with self.assertRaisesRegex(replay.ReplayError, state):
                    replay.validate_order(dict(ROW, status=state), EVENT)
        replay.validate_order(ROW, EVENT)
        replay.validate_order(dict(ROW, status="PUBLISHED"), EVENT)

    def test_cli_rejects_completed_order_before_publication_with_state_diagnostic(self):
        with tempfile.TemporaryDirectory() as tmp:
            event_file = Path(tmp) / "corrected.json"
            event_file.write_text(json.dumps(EVENT), encoding="utf-8")
            completed = dict(ROW, status="LAB_WORKFLOW_COMPLETED")
            with patch.object(replay, "read_source", return_value=json.dumps(EVENT)), \
                 patch.object(replay, "read_persisted_order", return_value=completed), \
                 patch.object(replay, "publish_event") as published, \
                 patch.object(replay, "append_audit") as audited:
                with self.assertRaisesRegex(
                        replay.ReplayError, "LAB_WORKFLOW_COMPLETED"):
                    replay.main([
                        "--event", str(event_file),
                        "--source-partition", "0", "--source-offset", "0",
                        "--accept-unparseable-source",
                    ])
                published.assert_not_called()
                audited.assert_not_called()

    def test_refuses_corrected_event_inconsistent_with_database(self):
        with self.assertRaises(replay.ReplayError):
            replay.validate_order(dict(ROW, treatment_id=999), EVENT)

    def test_dryrun_never_publishes_or_audits(self):
        with tempfile.TemporaryDirectory() as tmp:
            event_file = Path(tmp) / "corrected.json"
            event_file.write_text(json.dumps(EVENT), encoding="utf-8")
            with patch.object(replay, "read_source", return_value="{invalid"), \
                 patch.object(replay, "read_persisted_order", return_value=ROW), \
                 patch.object(replay, "publish_event") as published, \
                 patch.object(replay, "append_audit") as audited:
                result = replay.main([
                    "--event", str(event_file),
                    "--source-partition", "0", "--source-offset", "7",
                    "--accept-unparseable-source",
                ])
                self.assertEqual(result, 0)
                published.assert_not_called()
                audited.assert_not_called()

    def test_publish_requires_confirmation_and_audit_location(self):
        with self.assertRaisesRegex(replay.ReplayError, "requires both"):
            replay.main([
                "--event", "/does/not/matter",
                "--source-partition", "0", "--source-offset", "0", "--publish",
            ])

    def test_audit_surrounds_manually_confirmed_publication(self):
        with tempfile.TemporaryDirectory() as tmp:
            event_file = Path(tmp) / "corrected.json"
            event_file.write_text(json.dumps(EVENT), encoding="utf-8")
            audit_file = Path(tmp) / "operator.jsonl"
            with patch.object(replay, "read_source", return_value=json.dumps(EVENT)), \
                 patch.object(replay, "read_persisted_order", return_value=ROW), \
                 patch.object(replay, "publish_event") as published:
                result = replay.main([
                    "--event", str(event_file),
                    "--source-partition", "0", "--source-offset", "0",
                    "--publish", "--confirm-reviewed", "--audit-log", str(audit_file),
                ])
                self.assertEqual(result, 0)
                published.assert_called_once_with(EVENT)
                records = [json.loads(line) for line in audit_file.read_text().splitlines()]
                self.assertEqual([x["result"] for x in records], ["REQUESTED", "SUBMITTED"])
                self.assertEqual(records[0]["source_topic"], "order-topic.DLT")
                self.assertEqual(records[0]["order_id"], ORDER)


if __name__ == "__main__":
    unittest.main()
