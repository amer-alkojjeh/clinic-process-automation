"""QA-07 queued-order recovery safety contracts; no Docker calls."""
from dataclasses import replace
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock

SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import test_queued_order_recovery as queued
from tests.system.framework.database import LabOrder
from tests.system.framework.clients import ApiFailure


class QueuedRecoveryContracts(unittest.TestCase):
    def setUp(self):
        self.order = LabOrder(
            order_id="00000000-0000-0000-0000-000000000001",
            treatment_type="Teeth Whitening",
            product_id="<unspecified>",
            status="QUEUED",
            published=False,
            completed=False,
        )

    def test_exactly_one_persisted_unpublished_queued_order(self):
        self.assertEqual(queued.pending_order([self.order]), self.order)

    def test_rejects_missing_duplicate_or_malformed_queued_order(self):
        invalid = (
            [],
            [self.order, self.order],
            [replace(self.order, status="LAB_WORKFLOW_COMPLETED")],
            [replace(self.order, published=True)],
            [replace(self.order, completed=True)],
            [replace(self.order, order_id="not-uuid")],
            [replace(self.order, treatment_type="Routine Check Up")],
        )
        for rows in invalid:
            with self.subTest(rows=rows), self.assertRaises(
                    queued.QueuedRecoveryError):
                queued.pending_order(rows)

    def test_sanitized_failure_observations_never_expose_order_identity(self):
        observations = queued.sanitized_queue_status([self.order])
        self.assertEqual(observations, {
            "order_count": 1,
            "order_states": [{
                "status": "QUEUED", "published": False, "completed": False,
            }],
        })
        self.assertNotIn(self.order.order_id, str(observations))
        self.assertNotIn(self.order.treatment_type, str(observations))
        other = replace(self.order, status="INVALID-SECRET")
        self.assertEqual(
            queued.sanitized_queue_status([other])["order_states"][0]["status"],
            "OTHER",
        )
        self.assertEqual(
            queued.sanitized_queue_status([self.order] * 4)["order_count"], 4
        )
        self.assertEqual(
            len(queued.sanitized_queue_status([self.order] * 4)["order_states"]), 3
        )

    def test_camunda_history_transient_failures_are_bounded_by_polling(self):
        for suffix, category in (
            ("expected HTTP 200, received HTTP 500", "HTTP_500"),
            ("expected HTTP 200, received HTTP 502", "HTTP_502"),
            ("expected HTTP 200, received HTTP 503", "HTTP_503"),
            ("expected HTTP 200, received HTTP 504", "HTTP_504"),
            ("transport failure: TimeoutError", "TRANSPORT"),
        ):
            with self.subTest(category=category):
                api = Mock()
                api.lab_order_history_count.side_effect = [
                    ApiFailure("GET /engine-rest/history/variable-instance: " + suffix),
                    1,
                ]
                report = {}
                self.assertIsNone(
                    queued.observe_history_count(api, self.order.order_id, report)
                )
                self.assertEqual(report["transient_history_api_retries"], 1)
                self.assertEqual(report["last_transient_history_api_error"], category)
                self.assertEqual(
                    queued.observe_history_count(api, self.order.order_id, report), 1
                )

    def test_transport_diagnostics_disclose_only_known_error_classes(self):
        for suffix, expected in (
            ("URLError", "URLError"),
            ("TimeoutError", "TimeoutError"),
            ("PermissionError SECRET", "OTHER"),
        ):
            with self.subTest(suffix=suffix):
                exc = ApiFailure(
                    "GET /engine-rest/history/variable-instance: "
                    "transport failure: " + suffix)
                self.assertEqual(queued.transport_exception_category(exc), expected)

    def test_history_backend_probes_are_read_only_and_sanitized(self):
        from unittest.mock import patch
        import json
        manifest = {"project": "clinic-test-owned"}
        backend = Mock()
        backend.query.side_effect = ApiFailure(
            "GET /engine-rest/process-definition: transport failure: URLError")
        raw = json.dumps({
            "Running": False, "OOMKilled": True, "ExitCode": 137,
            "SensitiveRawState": "SHOULD_NOT_APPEAR"})
        with patch.object(queued, "require_owned") as authorized:
            with patch.object(queued.test_env, "docker", return_value=raw) as docker:
                result = queued.history_backend_observations(manifest, backend)
        authorized.assert_called_once_with(manifest)
        docker.assert_called_once_with(
            "inspect", "--format", "{{json .State}}",
            "clinic-test-owned-clinic-server")
        backend.query.assert_called_once_with(
            "/process-definition", key="lab_process")
        self.assertEqual(result["server_container"], {
            "running": False, "oom_killed": True, "exit_code": 137})
        self.assertEqual(result["camunda_definition_api"], "UNAVAILABLE")
        self.assertEqual(result["camunda_definition_failure_kind"], "URLError")
        self.assertNotIn("SHOULD_NOT_APPEAR", str(result))

    def test_history_probe_reports_healthy_camunda_separately(self):
        from unittest.mock import patch
        import json
        api = Mock()
        api.query.return_value = [{"key": "lab_process"}]
        with patch.object(queued, "require_owned"):
            with patch.object(queued.test_env, "docker", return_value=json.dumps(
                    {"Running": True, "OOMKilled": False, "ExitCode": 0})):
                status = queued.history_backend_observations(
                    {"project": "clinic-test-owned"}, api)
        self.assertEqual(status["camunda_definition_api"], "AVAILABLE")
        self.assertTrue(status["server_container"]["running"])

    def test_history_refuses_auth_and_query_errors(self):
        for status in (400, 401, 403, 404, 429):
            api = Mock()
            api.lab_order_history_count.side_effect = ApiFailure(
                "GET /engine-rest/history/variable-instance: "
                "expected HTTP 200, received HTTP " + str(status)
            )
            with self.subTest(status=status), self.assertRaises(ApiFailure):
                queued.observe_history_count(api, self.order.order_id, {})
        api = Mock()
        api.lab_order_history_count.return_value = 2
        with self.assertRaises(queued.QueuedRecoveryError):
            queued.observe_history_count(api, self.order.order_id, {})

    def test_completed_order_must_be_same_single_record(self):
        complete = replace(
            self.order, status="LAB_WORKFLOW_COMPLETED",
            published=True, completed=True)
        self.assertEqual(
            queued.completed_once([complete], self.order.order_id), complete)
        for rows in ([], [complete, complete], [self.order],
                     [replace(complete, order_id="00000000-0000-0000-0000-000000000002")],
                     [replace(complete, published=False)],
                     [replace(complete, completed=False)]):
            with self.subTest(rows=rows), self.assertRaises(
                    queued.QueuedRecoveryError):
                queued.completed_once(rows, self.order.order_id)


if __name__ == "__main__":
    unittest.main()
