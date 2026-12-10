"""QA-07 P-030..P-033: broker restart adapter safety tests (no Docker)."""
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import test_kafka_broker_restart as restart


class KafkaBrokerRestartContracts(unittest.TestCase):
    def setUp(self):
        self.manifest = {"run_id": "abcdef123456", "status": "running"}
        self.values = {"POSTGRES_USER": "generated",
                       "POSTGRES_DB": "generated"}
        self.order_id = "00000000-0000-0000-0000-000000000001"

    def test_seed_selection_requires_unique_completed_synthetic_order(self):
        row = self.order_id + "|71|LAB_WORKFLOW_COMPLETED"
        with patch.object(restart, "require_owned") as owner, patch.object(
                restart, "sql", return_value=row) as sql:
            self.assertEqual(
                restart.synthetic_completed_order(self.manifest, self.values),
                (self.order_id, 71))
        owner.assert_called_once_with(self.manifest)
        sql.assert_called_once_with(
            self.manifest, self.values,
            "SELECT order_id, treatment_id, status FROM lab_orders;")

    def test_rejects_multiple_invalid_or_unfinished_seed_rows(self):
        examples = (
            "",
            self.order_id + "|71|QUEUED",
            self.order_id + "|0|LAB_WORKFLOW_COMPLETED",
            "not-uuid|71|LAB_WORKFLOW_COMPLETED",
            self.order_id + "|71|LAB_WORKFLOW_COMPLETED\n" +
            self.order_id + "|72|LAB_WORKFLOW_COMPLETED",
        )
        with patch.object(restart, "require_owned"):
            for value in examples:
                with self.subTest(value=value), patch.object(
                        restart, "sql", return_value=value), self.assertRaises(
                        restart.BrokerRestartError):
                    restart.synthetic_completed_order(
                        self.manifest, self.values)

    def test_idempotence_checks_exact_one_historic_process_and_order(self):
        with patch.object(restart, "require_owned") as owner, patch.object(
                restart, "history_count", return_value=1) as history, patch.object(
                restart, "sql",
                return_value=self.order_id + "|LAB_WORKFLOW_COMPLETED") as sql:
            restart.check_one_process_and_order(
                self.manifest, self.values, self.order_id, 71)
        owner.assert_called_once_with(self.manifest)
        history.assert_called_once_with(self.manifest, self.values, self.order_id)
        self.assertIn("WHERE treatment_id=71", sql.call_args.args[2])

    def test_idempotence_refuses_new_process_or_changed_record(self):
        with patch.object(restart, "require_owned"), patch.object(
                restart, "history_count", return_value=2), patch.object(
                restart, "sql") as sql:
            with self.assertRaises(restart.BrokerRestartError):
                restart.check_one_process_and_order(
                    self.manifest, self.values, self.order_id, 71)
            sql.assert_not_called()
        with patch.object(restart, "require_owned"), patch.object(
                restart, "history_count", return_value=1), patch.object(
                restart, "sql", return_value=self.order_id + "|QUEUED"):
            with self.assertRaises(restart.BrokerRestartError):
                restart.check_one_process_and_order(
                    self.manifest, self.values, self.order_id, 71)


if __name__ == "__main__":
    unittest.main()
