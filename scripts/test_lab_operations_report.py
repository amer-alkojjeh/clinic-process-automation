import importlib.util
import io
import json
from pathlib import Path
import subprocess
import types
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

spec = importlib.util.spec_from_file_location(
    "lab_operations_report", Path(__file__).with_name("lab-operations-report.py"))
report = importlib.util.module_from_spec(spec)
spec.loader.exec_module(report)


class LabOperationsReportTests(unittest.TestCase):
    def test_multi_partition_dead_letter_offsets_are_historical(self):
        self.assertEqual(report.parse_topic_offsets(
            "order-topic.DLT:0:4\norder-topic.DLT:1:7\n", "order-topic.DLT"), 11)
        with self.assertRaises(report.ReportError):
            report.parse_topic_offsets("unrelated:0:3\n", "order-topic.DLT")

    def test_lag_parsed_from_kafka_group_description(self):
        value = ("GROUP TOPIC PARTITION CURRENT-OFFSET LOG-END-OFFSET LAG CONSUMER-ID HOST CLIENT-ID\n"
                 "lab order-topic 0 7 9 2 client /host app\n"
                 "lab order-topic 1 4 5 1 client /host app\n")
        self.assertEqual(report.parse_lab_consumer_lag(value), 3)
        with self.assertRaises(report.ReportError):
            report.parse_lab_consumer_lag("GROUP TOPIC PARTITION ...\n")

    def test_database_query_returns_only_aggregate_data(self):
        aggregate = {
            "states": {"QUEUED": 1, "PUBLISHED": 2, "PROCESSING": 0,
                       "LAB_WORKFLOW_COMPLETED": 3},
            "oldest_age_seconds": {"QUEUED": 400, "PUBLISHED": 22, "PROCESSING": 0},
        }
        process = subprocess.CompletedProcess([], 0, json.dumps(aggregate) + "\n", "")
        with patch.dict(report.os.environ, {"POSTGRES_USER": "clinic", "POSTGRES_DB": "clinic"}), \
             patch.object(report, "command", return_value=process) as called:
            snapshot = report.database_snapshot()
            self.assertEqual(snapshot["states"]["QUEUED"], 1)
            self.assertEqual(snapshot["oldest_age_seconds"]["QUEUED"], 400)
            self.assertNotIn("orderId", json.dumps(snapshot))
            self.assertIn("COUNT(*)", called.call_args.args[0][-1])

    def test_stale_orders_and_lag_are_warnings(self):
        snapshot = {
            "states": {"QUEUED": 2, "PUBLISHED": 0, "PROCESSING": 1,
                       "LAB_WORKFLOW_COMPLETED": 3},
            "oldest_age_seconds": {"QUEUED": 301, "PUBLISHED": 0, "PROCESSING": 601},
            "kafka": {"dead_letter_end_offset_sum": 9, "lab_consumer_lag": 2},
        }
        limits = types.SimpleNamespace(queued_age=300, published_age=600,
                                       processing_age=600, max_lag=0)
        self.assertEqual(report.classify(snapshot, limits),
                         ["stale_queued", "stale_processing", "kafka_consumer_lag"])
        snapshot["oldest_age_seconds"]["QUEUED"] = 0
        snapshot["oldest_age_seconds"]["PROCESSING"] = 0
        snapshot["kafka"]["lab_consumer_lag"] = 0
        # A nonzero DLT end offset means historical quarantine activity;
        # it must not be interpreted as unresolved work.
        self.assertEqual(report.classify(snapshot, limits), [])

    def test_ci_clean_snapshot_satisfies_all_aggregate_acceptance_invariants(self):
        snapshot = {
            "states": {"QUEUED": 0, "PUBLISHED": 0, "PROCESSING": 0,
                       "LAB_WORKFLOW_COMPLETED": 2},
            "oldest_age_seconds": {"QUEUED": 0, "PUBLISHED": 0, "PROCESSING": 0},
        }
        limits = types.SimpleNamespace(queued_age=300, published_age=600,
                                       processing_age=600, max_lag=0)
        with patch.object(report, "database_snapshot", return_value=snapshot), \
             patch.object(report, "dead_letter_end_offset_sum", return_value=1), \
             patch.object(report, "lab_consumer_lag", return_value=0):
            result = report.create_report(limits)
        self.assertEqual(result["status"], "ok")
        self.assertGreaterEqual(result["states"]["LAB_WORKFLOW_COMPLETED"], 2)
        self.assertGreaterEqual(result["kafka"]["dead_letter_end_offset_sum"], 1)
        self.assertEqual(result["kafka"]["lab_consumer_lag"], 0)
        self.assertTrue(all(value >= 0 for value in result["states"].values()))

    def test_unavailable_broker_metrics_are_explicit_warnings(self):
        snapshot = {
            "states": {"QUEUED": 0, "PUBLISHED": 0, "PROCESSING": 0,
                       "LAB_WORKFLOW_COMPLETED": 1},
            "oldest_age_seconds": {"QUEUED": 0, "PUBLISHED": 0, "PROCESSING": 0},
        }
        with patch.object(report, "database_snapshot", return_value=snapshot), \
             patch.object(report, "lab_consumer_lag", side_effect=report.ReportError("down")), \
             patch.object(report, "dead_letter_end_offset_sum", side_effect=report.ReportError("down")):
            result = report.create_report(types.SimpleNamespace(
                queued_age=300, published_age=600, processing_age=600, max_lag=0))
        self.assertEqual(result["status"], "warning")
        self.assertEqual(result["warnings"],
                         ["kafka_lag_unavailable", "dead_letter_offset_unavailable"])

    def test_cli_emits_json_and_optional_warning_exit_code(self):
        snapshot = {
            "states": {"QUEUED": 1, "PUBLISHED": 0, "PROCESSING": 0,
                       "LAB_WORKFLOW_COMPLETED": 0},
            "oldest_age_seconds": {"QUEUED": 900, "PUBLISHED": 0, "PROCESSING": 0},
            "kafka": {"dead_letter_end_offset_sum": 0, "lab_consumer_lag": 0},
            "status": "warning", "warnings": ["stale_queued"]
        }
        with patch.object(report, "create_report", return_value=snapshot):
            output = io.StringIO()
            with redirect_stdout(output):
                self.assertEqual(report.main(["--fail-on-warning"]), 2)
            self.assertEqual(json.loads(output.getvalue())["warnings"], ["stale_queued"])
            with redirect_stdout(io.StringIO()):
                self.assertEqual(report.main([]), 0)


if __name__ == "__main__":
    unittest.main()
